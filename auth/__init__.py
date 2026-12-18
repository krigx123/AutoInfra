"""Authentication and role-based access control for the AutoInfra API.

* security.py     Argon2id password hashing, password policy, JWT access tokens
* permissions.py  the role -> permission matrix (the single source of truth)
* service.py      user accounts, technician assignments, revocation, settings (PostgreSQL)
* deps.py         FastAPI dependencies: current user, require(permission), asset scoping, CSRF guard
* router.py       /auth/* and /admin/* routes
* bootstrap_admin.py  `python -m auth.bootstrap_admin`: create the first administrator safely
"""
