# Recolly web

Frontend for Recolly, the team workspace with a shared AI agent and searchable team memory.
Built from the PRD (v0.1) and Technical Design Document, and the "Recolly frontend spec and API contract" doc.

Stack: Next.js 16.5 (App Router), React 19, TypeScript, Tailwind CSS 4, TanStack Query, Zustand, react-markdown, Shiki.

## Run it

Needs Node.js 20.9 or newer.

```bash
npm install
cp .env.example .env.local   # optional: mocks are on by default
npm run dev                  # http://localhost:3000
```

It runs fully on an in-memory **mock backend**, so no server is needed. Mock data resets when you reload the page.

Routes: `/` is the public landing page (`src/app/page.tsx`, sections in `src/components/landing/`). `/app` sends a signed-in person to their first workspace, or to log in.

**Demo workspace.** "Try the demo" on the landing page opens the same mock backend for one browser tab, even on a site connected to the real one (`src/lib/api/demo.ts`). The banner says the data is made up and the answers are scripted. Signing in, signing up or opening an invite leaves the demo first, so real details are never typed into it.

Things to try in mock mode:

| Try this | What you see |
| --- | --- |
| In #backend, send `@agent why did we pick redis?` | A streamed reply with citation chips; click a chip to open the source |
| Click "Why did it say that?" under an answer | What Recolly found, what it used and what it was allowed to see |
| In #backend, send `Let's use Postgres LISTEN/NOTIFY for live chat` | "This may go against a team decision", with a link to the original chat |
| Right-click a message, Save as decision | The decision log, where someone confirms what the AI wrote |
| "Catch me up" in a channel header, or next to a repository under GitHub | A short summary with sources |
| Sidebar, Memory map | People, channels, decisions and code, and how they connect |
| Microphone in the message box | A voice note (in mock mode the transcript is a fixed sample) |
| Send `@agent rate limit test` | The rate-limit error with a Retry button |
| Remove your key and the workspace key on the AI keys page, then mention `@agent` (without reloading) | The no-key error |
| Ask `@agent` anything | The reply says whose key answered it, with Helpful 👍/👎 buttons |
| In a private chat, paste something like `sk_live_abcdefghijklmnop`, then Share | The share preview with the secret redacted |
| Log out, then log in as `wrong@example.com` | The login error |
| Type `@` or `#` in the message box | Suggestions for people, the agent and channels (arrow keys, Enter or Tab to pick) |
| Hover a message | React (one reaction per person; picking another replaces it), reply in thread, and edit or delete your own messages |
| Right-click a message (or Shift+F10) | The message menu: quick reactions, reply, copy, edit, delete |
| Sidebar, Browse channels, then open #frontend | A preview with a Join bar; you can't post until you join |
| Account settings | Link your GitHub account |
| Open #backend and wait about 12 seconds | A teammate posts in #general and its unread count goes up |
| #general, scroll up | "Load older messages" |
| Palette button bottom left (or Account, Appearance) | Switch between the Recall, Notebook and Signal themes |
| Open #general and wait about 7 seconds | "Sam Kim is typing…", then Sam's message |
| Ctrl K (Cmd K on Mac) | Memory search |

## Connect the real backend

Set in `.env.local`:

```
NEXT_PUBLIC_USE_MOCKS=false
NEXT_PUBLIC_API_URL=https://api.example.com
NEXT_PUBLIC_WS_URL=wss://api.example.com/ws
```

`NEXT_PUBLIC_API_URL` is also used at build time, so redeploy after changing it.

How it connects:

- `src/lib/api/wire.ts` maps the backend's answers to `src/lib/contract.ts`; `events.ts` does the same for live events.
- Sign-in: the backend returns a 15-minute access token, kept in memory, and an httpOnly refresh cookie. `/auth/*` is proxied through this site (`next.config.ts`) so browsers accept the cookie when the site and the API are on different domains.
- GitHub sign-in: set the backend's `GITHUB_OAUTH_REDIRECT_URL` to `https://<this site>/auth/github/callback`, and use the same address in the GitHub OAuth app.
- The backend's `FRONTEND_ORIGIN` must be this site's address (CORS and invite links).
- The live connection sends the access token as its first message, then `resubscribe` when a channel or private chat is new.

Good to know:

- Everyone in a workspace can read its public channels, but must join to post. New people start in the first public channel.
- Any channel member can retry a failed answer; it runs with their own access and keys.
- Voice notes are converted to a 16 kHz WAV in the browser (`src/lib/voice.ts`, 2 minutes at most), and the transcript goes in the message box to check before sending. Browsers only allow the microphone on HTTPS or localhost.
- Only admins see workspace keys. Members only see which provider they can fall back to (`GET /workspaces/:id/keys/shared`).

## Where things are

```
src/
  app/                      routes (each page wraps a client view in <Suspense>, needed with Cache Components)
    (auth)/                 login, signup, invite/[token], new (create workspace)
    (app)/w/[workspaceId]/  workspace shell: c/[channelId], p/[conversationId], settings/*
    settings/               my keys, account
  components/
    ui/                     buttons, inputs, dialog, avatar, badges
    shell/                  app shell, workspace rail, sidebar, context panel
    chat/                   message list, message, composer with key line, markdown, citation chip
    views/                  one file per screen
  lib/
    contract.ts             shared API types (agree these with the backend)
    api/                    ApiClient interface, real client and its mapping, mock/real switch
    realtime.ts             socket client (real and fake)
    queries.ts              TanStack Query hooks and socket-to-cache sync
    store.ts                UI state: context panel, theme, agent errors
  mocks/                    in-memory backend and seed data
```

## Themes

There are three themes, picked with `data-theme` on `<html>` and saved in localStorage on the device. New visitors get `DEFAULT_THEME` from `src/lib/themes.ts`:

| Theme | Look | Agent sources shown as |
| --- | --- | --- |
| `signal` (default) | Black terminal, amber and cyan, all monospace, scanlines | A source list under the answer |
| `recall` | Ink and lime, Space Grotesk headings | A connected trail above the answer |
| `notebook` | Paper and forest green, Fraunces serif | Side notes next to the answer (wide screens) |

All colours, fonts and corner radii are CSS variables in `src/app/globals.css`, so a theme is one block there; components only use the tokens. The logo (`src/components/ui/logo.tsx`) has one drawing per theme, and CSS shows the right one. A small script in `layout.tsx` applies the saved theme before the page paints. Motion is turned off for people who set "reduce motion" in their OS.

Typing indicators use the `typing` socket event already in `contract.ts` (client sends `{type:"typing", channelId}` at most every 3 seconds; server broadcasts `{type:"typing", channelId, userId}`).

## Status against the spec's screen list

All 17 screens are built: sign up and log in, add API key (onboarding), create workspace, invite and accept (including people who are logged out), app shell (desktop and mobile drawer), channel chat with threads, markdown, syntax-coloured code, @ and # mentions, reactions, edit and delete, unread counts and older messages, streamed agent replies with error states, private agent chat, channel settings, members and roles, my API keys, citation chips and source panel, GitHub repos, share with preview, workspace settings with the workspace key, workspace search, and the usage dashboard. Added after the spec: decision log and decision reminders, "Why did it say that?", catch-up summaries, memory map, voice notes and the demo workspace.

Not built yet:

- The agent suggesting decisions on its own. People choose the chat to save, the AI writes it up, and a person confirms it (F19)
- Notifications for mentions (needs a backend design)

Note: shadcn/ui was planned, but its registry was unreachable from the build environment, so the UI components in `components/ui` are hand-written with Tailwind. You can add shadcn/ui later with `npx shadcn@latest init`.

## Scripts

`npm run dev` · `npm run build` · `npm start` · `npm run lint`
