# Instructions for Claude Code

- `docs/PLAN.md` and `SECURITY.md` are the source of truth.
- Plan first. Implement only the approved phase, then stop for review.
- List files and changes before editing.
- Ask before adding a dependency or expanding scope.
- All actions go through typed tools and the policy layer. No arbitrary shell execution by the model.
- Test success, failure, permission denial, expired credentials, prompt injection and cancellation.
- Use synthetic data only. Never write secrets to code or logs.
- Run the tests and report exact results.
