# Kimega website

Content site for kimega.bot: Ki + Omega, supported by the Hive Mind DUNA.

This is a standalone, buildless website. Open `index.html` through any local static server, for example `python3 -m http.server 4173`. No package installation, model key, or environment variables are needed.

Deploy this directory as the Vercel project root (`website` in the kiomega-bot repository), with framework Other, no build command, and output directory `.`. Production domain: `kimega.bot`; redirect `www.kimega.bot` to the apex.

## Scope

The user requested a content-only site on November 29, 2026. Signup/login and the Hive Mind welcome are explicitly labeled previews. There is no authentication, personal-data collection, storage, analytics, live AI, or actual Kiduna onboarding connection. The interest buttons only change local page text and do not persist. Google Fonts serves the typography; system fonts provide a fallback.

The site describes intended collaboration and distinguishes it from the initial bot experiment. This directory does not modify the bot, its memory, credentials, or Telegram runtime.

## Future integration

Connect signup/login to the real Kiduna onboarding only after verifying the deployed receiving flow. Carry the source (`kimega`), purpose (`ki-omega-collaboration`), intended community (`hive-mind`), and voluntarily selected interest through onboarding, then welcome the authenticated user through the Hive Mind Guide. Referral context must not grant community membership or permission. Do not assume query parameters alone establish this integration.
