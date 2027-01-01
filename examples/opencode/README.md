# OpenCode onboarding example

Use an empty synthetic root and the existing authenticated PMCM loopback service. Replace `DEMO_ROOT` with the chosen absolute directory and `PMCM_URL` with the dashboard's loopback URL.

```sh
pmcm project add Demo "$DEMO_ROOT"
pmcm requirements import -p Demo examples/opencode/requirements.md
pmcm task create -p Demo "Verify the status note" --requirement REQ-001 --criterion "The status note can be retrieved"
pmcm memory put -p Demo decision "Continuation fixture" --body "The approved demo tag is ORCHID."
pmcm opencode enable -p Demo "$PMCM_URL"
opencode --standalone "$DEMO_ROOT"
```

Enter **Continue** in the OpenCode session. The PMCM OpenCode panel can show the session, active task, observed model and context estimate. Use `pmcm opencode disable -p Demo` to revoke bridge access. A freshly registered root and its own credentials provide the same setup path for each future authorized project.
