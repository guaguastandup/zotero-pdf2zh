# Optional task statistics

Successful task results may include `translationStats`, with `usage`, `timing`,
`cost` and `available`. Historical records derive their statistics from that
same result. Clients that do not understand the field can continue using the
existing file list and download APIs.

Structured engine usage takes precedence; otherwise the Server parses only
output scoped to the same task. Main-translator and total usage are not added
together. Missing or ambiguous values remain null with a reason. Server time
is not end-to-end client time. Statistics extraction errors do not change a
translation's outcome.

No model prices are supplied. An operator may supply a local `pricing.json` in
the Server configuration directory, or set `PDF2ZH_PRICING_FILE` in the Server
environment. The JSON object has optional `version` and `source` labels and
`models` / `providers` maps, with nonnegative `input_per_million`,
`cached_input_per_million` and `output_per_million` USD rates. Prices are
operator-provided estimates, not provider invoices. Missing rates, unknown
cache usage when rates differ, incompatible providers or multiple possible
models yield a null estimate. Paths, credentials and raw logs are never
returned as part of statistics. No API parameter accepts a price or log path.

Provider-specific rates take precedence only when provider identity is
established. For configurable OpenAI-compatible services, a service label is
not proof of the billing provider: the Server recognizes only explicit
canonical HTTPS endpoints and otherwise returns an unavailable estimate when
pricing would be ambiguous. Bare global model rates remain usable when no
provider-specific table conflicts. Explicit provider/model conflicts are not
estimated. Identical copies of one captured usage record are not added
together; repeated records within one task can represent retries and make the
log-derived total and estimate unavailable. Malformed, truncated or
internally inconsistent log counts are not priced.
