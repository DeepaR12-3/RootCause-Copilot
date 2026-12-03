# Database connection failures

## Symptoms
Services log errors such as connection refused, connection timed out, or could not connect to server. Requests that need the database return HTTP 503 or 500. Services that call those services report upstream errors, so the visible failure is often several hops away from the database.

## How to investigate
First check whether the database itself is running and ready. Connection refused usually means nothing is listening on that host and port: the database is down or the address is wrong. A timeout usually means a network or firewall problem, or an overloaded database. Too many connections means the connection pool is exhausted. Authentication errors point to wrong credentials, not to an outage.

## Telling cause from symptom
When several services fail at the same moment and they all share one database, suspect the database first. Application errors that begin exactly when the database became unavailable are consequences and not separate bugs.

## Resolution
Restore the database, then confirm the applications reconnect. Add connection retries with backoff, and make sure a readiness probe reflects what the service really needs.
