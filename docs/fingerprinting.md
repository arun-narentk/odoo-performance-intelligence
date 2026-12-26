# SQL fingerprinting

A fingerprint is the SHA-256 of the normalised SQL and `RULES_VERSION`. The normalised text is
kept beside it. It is a token reader, **not a SQL parser**.

## Rules

| Input | Becomes |
|---|---|
| Spaces, line breaks, comments (also nested) | one space or nothing |
| Unquoted words | lower case (PostgreSQL ignores their case) |
| Strings (`'..'`, `E'..'`, `$tag$..$tag$`, `b'..'`), numbers, `%s`, `%(a)s`, `$1` | `?` |
| `%%` | `%` |
| `in (?, ?)`, `in ?`, `array[?, ?]` | `in (?+)`, `array[?+]` |
| `values` rows made only of values, including one `?` per row | `values (?+)` |
| Savepoint names | `?` |
| `str()` of a byte string (`b'INSERT ...'`) | decoded first |

Kept as written: quoted identifiers, `true`, `false`, `null`, JSON keys after `->` and `->>`,
column numbers in `ORDER BY` and `GROUP BY`.

## Limits

- The same meaning written differently gives two fingerprints (`a=1 AND b=2` and `b=2 AND a=1`,
  `x != 1` and `x <> 1`, aliases, `IN` and `= ANY`).
- `LIMIT 1` and `LIMIT 80` match, as do two type sizes such as `varchar(10)` and `varchar(20)`.
- A literal that picks behaviour (for example `date_trunc('day', d)` and `'month'`) is replaced,
  so those two match.
- Rows with expressions, such as `values (now())`, are not collapsed.
- Table names built at run time give many fingerprints.
- Non-standard string settings (`standard_conforming_strings = off`) are not handled.
- psycopg2 `Composed` objects cannot be read. They are counted as unreadable.
- One fingerprint can come from several code lines. In the samples, `batch_read` and
  `browse_one_by_one` share one. N+1 detection must group by call site **and** fingerprint.

## Privacy

Original SQL is kept as an example only when no value was written inside it.
JSON keys stay in the output, so a key holding personal data would show.
