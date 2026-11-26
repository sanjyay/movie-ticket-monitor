# Implementation decisions

- The loopback simulator uses an explicit fixture contract. BookMyShow and District
  remain disabled until there is verified evidence and permission for each route.
- Python 3.12 is the common baseline. Production has no AI dependencies.
- Price limits apply to each ticket in the configured currency. Unknown prices do
  not qualify against a ceiling. Adjacency must come directly from the adapter.
