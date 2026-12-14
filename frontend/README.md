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

Things to try in mock mode:

| Try this | What you see |
| --- | --- |
| In #backend, send `@agent why did we pick redis?` | A streamed reply with citation chips; click a chip to open the source |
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

The backend must implement `src/lib/contract.ts` (types and routes). Assumptions to confirm with the backend developer:

- Session is an httpOnly cookie; requests use `credentials: "include"` (so CORS must allow credentials).
- The socket gets a short-lived token from `GET /ws-token` and connects to `WS_URL?token=...`.
- Private agent chat replies stream over the same socket events, with the conversation id in `channelId`. The design doc does not define private-chat events yet.
- Routes marked "added" in `contract.ts` are not in the design doc yet, including reactions, channel join/leave, `PUT /messages/:id/feedback`, `GET /workspaces/:id/keys` and `GET /auth/github?link=1`.
- Posting in a channel needs membership: the backend should return 403 if a non-member posts.
- Agent messages carry `keyUsed` (whose key answered) so the UI can show it. Key order: the asker's own key first, then the workspace key.
- One reaction per person per message: adding a reaction replaces that person's previous one.
- Mentions are stored in message bodies as `<@userId>` and `<#channelId>`; `@agent` stays plain text. The backend should keep these tokens as they are (and can use them for notifications).
- Unread counts: `GET /workspaces/:id/channels` returns `unreadCount`; the client increases it live and sends `read.ack` when a channel is open.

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
    api/                    ApiClient interface, http client, mock/real switch
    realtime.ts             socket client (real and fake)
    queries.ts              TanStack Query hooks and socket-to-cache sync
    store.ts                UI state: context panel, theme, agent errors
  mocks/                    in-memory backend and seed data
```

## Themes

There are three themes, picked with `data-theme` on `<html>` and saved in localStorage on the device:

| Theme | Look | Agent sources shown as |
| --- | --- | --- |
| `recall` (default) | Ink and lime, Space Grotesk headings | A connected trail above the answer |
| `notebook` | Paper and forest green, Fraunces serif | Side notes next to the answer (wide screens) |
| `signal` | Black terminal, amber and cyan, all monospace, scanlines | A source list under the answer |

All colours, fonts and corner radii are CSS variables in `src/app/globals.css`, so a theme is one block there; components only use the tokens. The logo (`src/components/ui/logo.tsx`) has one drawing per theme, and CSS shows the right one. A small script in `layout.tsx` applies the saved theme before the page paints. Motion is turned off for people who set "reduce motion" in their OS.

Typing indicators use the `typing` socket event already in `contract.ts` (client sends `{type:"typing", channelId}` at most every 3 seconds; server broadcasts `{type:"typing", channelId, userId}`).

## Status against the spec's screen list

All 17 screens are built: sign up and log in, add API key (onboarding), create workspace, invite and accept (including people who are logged out), app shell (desktop and mobile drawer), channel chat with threads, markdown, syntax-coloured code, @ and # mentions, reactions, edit and delete, unread counts and older messages, streamed agent replies with error states, private agent chat, channel settings, members and roles, my API keys, citation chips and source panel, GitHub repos, share with preview, workspace settings with the workspace key, workspace search, and the usage dashboard.

Not built yet:

- Decision log (F19), waiting on a team decision about whether the agent suggests entries on its own
- Notifications for mentions (needs a backend design)

Note: shadcn/ui was planned, but its registry was unreachable from the build environment, so the UI components in `components/ui` are hand-written with Tailwind. You can add shadcn/ui later with `npx shadcn@latest init`.

## Scripts

`npm run dev` · `npm run build` · `npm start` · `npm run lint`
