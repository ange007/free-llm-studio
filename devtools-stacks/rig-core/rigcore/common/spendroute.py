"""`rigcore.common.spendroute` - the rig-api route files of the spend window: where a host reads the URL and the token of the
narrow spend route from. One owner, so `rigcore.budget` (the run's spend ceiling) and `rigcore.assessment` (the task-assessment
door, the same rig-api) name the same files without importing each other."""

SPEND_URL_FILE = "/etc/free-llm/spend-window.url"
SPEND_TOKEN_FILE = "/etc/free-llm/spend-window.token"

__all__ = ["SPEND_URL_FILE", "SPEND_TOKEN_FILE"]
