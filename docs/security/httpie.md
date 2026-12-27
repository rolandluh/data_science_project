# Try the login server with HTTPie

HTTPie is a program that sends requests from the terminal. Install it with `uv tool install httpie`. Start the login
server first (`setup.md`). `--session=ev` remembers the login between commands. Use an invented email and password.

```powershell
# Is the server healthy?
http :3000/health

# Create an account (HTTPie asks for nothing: replace the values)
http --session=ev POST :3000/auth/register name=Test email=test@example.org password="<at least 10 characters>"

# Who am I?
http --session=ev :3000/auth/me

# Log out, log in
http --session=ev POST :3000/auth/logout
http --session=ev POST :3000/auth/login email=test@example.org password="<the same password>"

# Continue as a guest
http --session=ev POST :3000/auth/guest

# An error in the common format
http :3000/nothing

# See the rate limit: the 11th attempt within a minute gives 429 and "Retry-After"
1..11 | ForEach-Object { http --ignore-stdin -h POST :3000/auth/login email=test@example.org password=wrong | Select-String "HTTP/", "Retry-After" }
```

With `ARCJET_MODE=LIVE` Arcjet blocks these commands with `403`, because HTTPie is an automated program. Use `DRY_RUN`.
