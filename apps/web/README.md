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

The frontend renders `question`, `review`, `draft`, and `error` states returned by the API.
It must not call Dify directly or infer product state from AI-generated text.

Create the application in this directory with the current recommended `create-next-app` defaults.

