## Report Exports

CSV report exports are intended for spreadsheet downloads. String cells that
start with spreadsheet formula prefixes are prefixed with an apostrophe before
serialization, so opening the file does not evaluate user-controlled text as a
formula.

JSON report exports are intended for structured consumers. They preserve the
original field values and rely on JSON encoding rather than CSV formula
neutralization.
