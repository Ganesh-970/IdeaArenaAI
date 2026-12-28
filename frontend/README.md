# IdeaArena AI — Frontend

Interactive React + TypeScript + Vite Progressive Web App (PWA) for **IdeaArena AI**.

> Live deployment: **[idea-arena-ai.vercel.app](https://idea-arena-ai.vercel.app)** · [Back to main README](../README.md)

## Tech Stack

- **React 19** & **TypeScript 6**
- **Vite 8** with path alias `@` → `./src`
- **Tailwind CSS 4** (`@tailwindcss/vite`)
- **Framer Motion** for UI transitions and animations
- **WebGL Animated Gradient** with error boundary fallback
- **PWA Support** via `public/manifest.webmanifest` and `public/sw.js`

## Features

- Submit business/product ideas for structured AI rubric evaluation
- Multilingual UI supporting **English (`en`)**, **Hindi (`hi`)**, **Tamil (`ta`)**, and **Telugu (`te`)**
- Authentication, password-reset OTP flow, evaluation history, and admin view
- Native browser **Install App** prompt on HTTPS / `localhost` (on iOS Safari, use **Share → Add to Home Screen**)

## Getting Started

```bash
npm install
npm run dev
```

The dev server starts at `http://localhost:5173`.

### Environment Variables

Create a `.env` file in `frontend/` if you want to point to a deployed backend instead of localhost:

```env
VITE_API_URL=http://127.0.0.1:8000
```

## Available Scripts

| Command | Description |
| :--- | :--- |
| `npm run dev` | Start the Vite development server |
| `npm run build` | Type-check (`tsc -b`) and build for production |
| `npm run lint` | Run ESLint across the project |
| `npm run preview` | Preview the production build locally |

## Directory Layout

```text
frontend/
├── public/
│   ├── icons/                   # App icons (192x192, 512x512)
│   ├── manifest.webmanifest     # PWA manifest
│   └── sw.js                    # Service worker
├── src/
│   ├── components/
│   │   ├── EyeTracking.tsx      # Interactive eye-tracking UI component
│   │   └── ui/                  # Animated gradient & WebGL error boundary
│   ├── lib/utils.ts             # Shared class utilities
│   ├── App.tsx                  # Main application logic & views
│   ├── App.css                  # Component & layout styles
│   ├── index.css                # Tailwind & global styles
│   └── main.tsx                 # App entry point
├── index.html
├── package.json
└── vite.config.ts
```
