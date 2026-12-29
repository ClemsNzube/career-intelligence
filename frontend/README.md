# Career Intelligence frontend

The frontend is a Next.js App Router application using React, TypeScript,
Tailwind CSS, and TanStack Query.

## Run locally

Use Node.js 22.18 or newer.

From this directory:

```bash
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). Run `npm run lint` and
`npm run build` to validate changes.

The frontend talks directly to Django at
`http://localhost:8000/api` by default. To use another API origin, copy
`.env.example` to `.env.local` and set `NEXT_PUBLIC_API_BASE_URL`.
To enable Google sign-up and sign-in, set `NEXT_PUBLIC_GOOGLE_CLIENT_ID` to the
Google OAuth Web client ID. Configure the same ID as `GOOGLE_OAUTH_CLIENT_ID`
in Django and authorize the frontend origin in Google Cloud Console.

The login and registration pages use JWT access tokens in memory and an
HttpOnly refresh cookie. Email/password registration sends a verification link;
the account can sign in after the link is confirmed. For local development,
verification emails are printed in the Django runserver terminal unless SMTP
credentials are configured. New passwords must be at least 12 characters and
pass the backend's password validators; the password field includes a show/hide
control. The dashboard reads profiles,
recommendations, and application tracking data from the backend. Start Django
and PostgreSQL using the instructions in the [backend README](../README.md).

After registration, `/setup` guides candidates through career preferences and
either CV upload/review or a structured CV builder with repeatable experience
and education sections, an inline writing coach, a live ATS-friendly preview,
and one AI-generated editable draft. The draft uses the AI provider configured
by Django; review the backend's provider configuration and data-handling
guidance before collecting real candidate information.
