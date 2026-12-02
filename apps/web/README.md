# StoryGlow Web

The frontend teammate owns this application.

## Agreed stack

- Next.js App Router
- TypeScript
- Tailwind CSS and shadcn/ui
- TanStack Query for server state
- React Hook Form and Zod for story-card editing
- Vitest and Testing Library for component tests
- Playwright for end-to-end tests

## Boundary

The frontend renders `question`, `review`, `draft`, and `complete` states returned by the API.
Failures use the separate `ErrorResponse` envelope. The frontend must not call Dify directly or
infer product state from AI-generated text.

Create the application in this directory with the current recommended `create-next-app` defaults.

## API types

The backend contract is committed at `../../contracts/openapi.json`. After the Next.js application
is initialized, generate TypeScript types from that file rather than duplicating backend models:

```bash
npx openapi-typescript ../../contracts/openapi.json -o src/types/api.generated.ts
```

Regenerate the types whenever `contracts/openapi.json` changes.
