"""
service layer. this sits between the controllers and the ORM and holds the
business logic. the most important piece here is "finance_service", which owns
every profit/loss calculation.

keeping the maths out of the route handlers means it can be unit tested without
spinning up HTTP, and it keeps a single definition of "what profit means" for
the dashboard, the financials page and the tests alike.
"""
