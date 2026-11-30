# Kimega's Omega runner

- Pin Omega to v0.1.23 (the plugin and memory patch are written for it). A newer
  Omega needs the provider plugin ported (v0.2 calls `chat(LLMRequest)`).
- Nothing here calls Ki, Telegram, a shell, files, the web or messages. Keep
  `plugin/boundary.py` as the only door for the model's commands, and add a
  test there for every new command.
- Keys stay in the private `.env` and the container's proxy. Never print them.
- Never delete the `/data` volume: it holds people's notebooks.
- Job logs (`OMEGA_KEEP_LOGS=on`) hold task text: testing only.
- The earlier Telegram bot is retired; its last version is commit `8ed6162`. Do not
  bring it back into `main` or `dev`.
- README.md is for people (Elias, David, Ki's team): keep it plain and true to the code.

Checks: `python3 -m unittest discover -s tests`.
