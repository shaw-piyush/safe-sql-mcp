"""Decide whether a SQL query is safe to run. No database or MCP code in here."""

import re
from collections.abc import Collection
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, SqlglotError

MAX_LENGTH = 4000

# everything below is an allowlist: a node type that isn't listed is rejected,
# including ones a future sqlglot version might add

QUERIES = {exp.Select, exp.Union, exp.Intersect, exp.Except}

SYNTAX = QUERIES | {
    # clauses
    *(exp.Subquery, exp.With, exp.CTE, exp.From, exp.Join, exp.Lateral, exp.Where, exp.Group),
    *(exp.Rollup, exp.Cube, exp.GroupingSets, exp.Having, exp.Order, exp.Ordered, exp.Distinct),
    *(exp.Limit, exp.Offset, exp.Fetch, exp.LimitOptions, exp.Values, exp.Tuple),
    *(exp.Window, exp.WindowSpec, exp.Filter, exp.WithinGroup),
    # names and values
    *(exp.Table, exp.TableAlias, exp.Column, exp.Identifier, exp.Alias, exp.Star, exp.Paren),
    *(exp.Literal, exp.Boolean, exp.Null, exp.Interval, exp.Var, exp.Array),
    *(exp.Cast, exp.DataType, exp.DataTypeParam),
    # operators
    *(exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Is),
    *(exp.NullSafeEQ, exp.NullSafeNEQ, exp.In, exp.Between, exp.Exists, exp.Any, exp.All),
    *(exp.Like, exp.ILike, exp.SimilarTo, exp.RegexpLike, exp.RegexpILike, exp.Escape),
    *(exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod, exp.Neg, exp.DPipe, exp.AtTimeZone),
}

FUNCTIONS = {
    # aggregates
    *(exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.ArrayAgg, exp.GroupConcat),
    *(exp.LogicalAnd, exp.LogicalOr, exp.Corr, exp.Mode, exp.PercentileCont, exp.PercentileDisc),
    *(exp.Stddev, exp.StddevPop, exp.StddevSamp, exp.Variance, exp.VariancePop),
    # window
    *(exp.RowNumber, exp.Rank, exp.DenseRank, exp.PercentRank, exp.CumeDist, exp.Ntile),
    *(exp.Lag, exp.Lead, exp.FirstValue, exp.LastValue, exp.NthValue),
    # dates
    *(exp.CurrentDate, exp.CurrentTimestamp, exp.Date, exp.DateBin, exp.Extract),
    *(exp.TimestampTrunc, exp.TimeToStr, exp.StrToDate, exp.StrToTime, exp.UnixToTime),
    *(exp.MakeInterval, exp.JustifyDays, exp.JustifyHours, exp.JustifyInterval),
    # strings; no repeat, lpad or rpad, which can build huge values from a short query
    *(exp.Concat, exp.ConcatWs, exp.Initcap, exp.Left, exp.Length, exp.Lower, exp.Right),
    *(exp.RegexpReplace, exp.Replace, exp.Reverse, exp.SplitPart, exp.StartsWith),
    *(exp.StrPosition, exp.Substring, exp.Trim, exp.Upper),
    # math
    *(exp.Abs, exp.Ceil, exp.Exp, exp.Floor, exp.Greatest, exp.Least, exp.Ln, exp.Log, exp.Pow),
    *(exp.Round, exp.Sign, exp.Sqrt, exp.Trunc, exp.WidthBucket),
    # conditionals
    *(exp.Case, exp.If, exp.Coalesce, exp.Nullif),
}

ALLOWED_NODES = SYNTAX | FUNCTIONS

# functions sqlglot has no node type for
NAMED_FUNCTIONS = {"age", "make_date"}

# not regclass and friends, which read the catalog
CAST_TYPES = {
    *(exp.DType.SMALLINT, exp.DType.INT, exp.DType.BIGINT, exp.DType.DECIMAL),
    *(exp.DType.FLOAT, exp.DType.DOUBLE, exp.DType.BOOLEAN, exp.DType.ARRAY),
    *(exp.DType.CHAR, exp.DType.VARCHAR, exp.DType.TEXT),
    *(exp.DType.DATE, exp.DType.TIME, exp.DType.TIMESTAMP, exp.DType.TIMESTAMPTZ),
    exp.DType.INTERVAL,
}

# Postgres runs these as functions, but sqlglot sees a plain column
KEYWORD_FUNCTIONS = {"user", "current_role", "system_user"}

# t.f means f(t) when t has no column f, so these are function calls that look like columns
ROW_FUNCTIONS = {
    *("any_out", "anycompatible_out", "anycompatiblenonarray_out", "anyelement_out"),
    *("anynonarray_out", "concat", "hash_record", "json_build_array", "json_build_object"),
    *("jsonb_build_array", "jsonb_build_object", "num_nonnulls", "num_nulls"),
    *("pg_collation_for", "pg_column_compression", "pg_column_size", "pg_typeof"),
    *("quote_literal", "quote_nullable", "record_out", "record_send", "row_to_json"),
    *("to_json", "to_jsonb"),
}

# Postgres stops reading at a NUL byte and can't encode lone surrogates
BAD_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str


class _Rejected(Exception):
    pass


def check(sql: str, tables: Collection[str]) -> Verdict:
    """Allow one SELECT over the given public tables and reject everything else."""
    try:
        for node in _parse(sql).walk():
            _check_node(node, tables)
    except _Rejected as e:
        return Verdict(False, str(e))
    except RecursionError:
        return Verdict(False, "the query is nested too deeply")
    except Exception:
        # a sqlglot bug or a tree shape not handled here; what can't be checked can't run
        return Verdict(False, "could not analyse the query")
    return Verdict(True, "ok")


def _parse(sql: str) -> exp.Expr:
    if len(sql) > MAX_LENGTH:
        raise _Rejected(f"the query is {len(sql)} characters long, the limit is {MAX_LENGTH}")
    if BAD_CHARACTERS.search(sql):
        raise _Rejected("the query contains control characters")

    try:
        parsed = sqlglot.parse(sql, read="postgres")
    except ParseError as e:
        # str(e) has terminal colour codes in it
        error = e.errors[0] if e.errors else {}
        detail = f"{error.get('description', 'syntax error')} (line {error.get('line')})"
        raise _Rejected(f"could not parse the query: {detail}") from None
    except SqlglotError as e:
        raise _Rejected(f"could not parse the query: {e}") from None

    # a trailing semicolon leaves None or an empty Semicolon node behind
    statements = [s for s in parsed if s is not None and not isinstance(s, exp.Semicolon)]
    if not statements:
        raise _Rejected("the query is empty")
    if len(statements) > 1:
        raise _Rejected(f"only one statement is allowed, got {len(statements)}")
    if type(statements[0].unnest()) not in QUERIES:
        raise _Rejected("only SELECT queries are allowed")
    return statements[0]


def _check_node(node: exp.Expr, tables: Collection[str]) -> None:
    if isinstance(node, exp.Anonymous):
        if not isinstance(node.this, str) or node.name.lower() not in NAMED_FUNCTIONS:
            raise _Rejected(f"function {node.name} is not allowed")
    elif type(node) not in ALLOWED_NODES:
        raise _Rejected(f"{_describe(node)} is not allowed")
    elif isinstance(node, exp.Table):
        _check_table(node, tables)
    elif isinstance(node, exp.Column):
        _check_column(node)
    elif isinstance(node, exp.DataType) and node.this not in CAST_TYPES:
        raise _Rejected(f"type {node.sql('postgres').lower()} is not allowed")


def _describe(node: exp.Expr) -> str:
    if isinstance(node, exp.Into):
        return "SELECT INTO"
    if isinstance(node, exp.Lock):
        return "a locking clause (FOR UPDATE, FOR SHARE)"
    if isinstance(node, exp.Dot):
        return "calling schema.function or reading (row).field"
    if isinstance(node, exp.ObjectIdentifier):
        return f"type {node.sql('postgres').lower()}"
    if isinstance(node, exp.Func):
        return f"function {node.sql('postgres').split('(')[0].lower()}"
    return node.key.upper()


def _check_table(table: exp.Table, tables: Collection[str]) -> None:
    if not isinstance(table.this, exp.Identifier):
        raise _Rejected("only tables and subqueries are allowed in FROM")

    name = _fold(table.this)
    schema = table.args.get("db")
    if table.args.get("catalog") or (schema and _fold(schema) != "public"):
        raise _Rejected("only the public schema is allowed")
    if name not in tables and (schema or name not in _visible_ctes(table)):
        raise _Rejected(f"unknown table {name}")


def _check_column(column: exp.Column) -> None:
    if not isinstance(column.this, exp.Identifier):
        return  # t.*
    name = _fold(column.this)
    if column.table and name in ROW_FUNCTIONS:
        raise _Rejected(f"{column.table}.{name} can be a function call; use a column alias instead")
    if not column.table and not column.this.quoted and name in KEYWORD_FUNCTIONS:
        raise _Rejected(f"function {name} is not allowed")


def _visible_ctes(table: exp.Table) -> set[str]:
    """Names of the CTEs this reference can see, by the same scoping rules as Postgres.

    Checking for a CTE of that name anywhere in the query isn't enough. In
    `WITH pg_user AS (SELECT * FROM pg_user) ...` the inner pg_user is the real catalog view.
    """
    visible: list[exp.Expr] = []
    node: exp.Expr = table
    while parent := node.parent:
        if isinstance(parent, exp.With):
            # inside a CTE: only earlier ones, unless the WITH is recursive
            ctes = parent.expressions
            visible += ctes if parent.recursive else ctes[: ctes.index(node)]
        elif (with_ := parent.args.get("with_")) and with_ is not node:
            visible += with_.expressions
        node = parent
    return {_fold(cte.args["alias"].this) for cte in visible}


def _fold(identifier: exp.Identifier) -> str:
    """Postgres lowercases names unless they are quoted."""
    return identifier.name if identifier.quoted else identifier.name.lower()
