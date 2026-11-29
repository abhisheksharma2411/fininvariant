# Security policy

FinInvariant runs untrusted code (services written or modified by coding
agents) in local subprocesses. It does not sandbox them beyond process
isolation, a stripped environment and timeouts. Run benchmark evaluations
inside the provided container or a disposable VM.

The project never contacts a real payment provider and contains no
credentials. Webhook secrets in task configurations are fixed test values.

To report a vulnerability, use GitHub's private "Report a vulnerability" form
on this repository's Security tab. Please do not open a public issue.
