# React + Vite
 
*This first section comes with the Vite + React template by default.*
 
This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.
 
Currently, two official plugins are available:
 
- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)
 
## React Compiler
 
The React Compiler is not enabled on this template because of its impact on dev and build performance. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).
 
## Expanding the ESLint configuration
 
If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and [`typescript-eslint`](https://typescript-eslint.io) in your project.
 
# Instructions for newcomers (Important)
 
## Pages
 
Adding pages is pretty simple with React Router. Add each page to the router object in `main.jsx`, with its path and React component. If you need a consistent layout across pages, such as a navigation bar, modify the layout object.
 
## Organisation
 
Keep all files in their matching folders:
 
- **Components** go in the `components` folder.
- **Pages** go in the `pages` folder.
- **Assets** (such as images and fonts) go in the `assets` folder.
- **Utils** (shared variables/functions) go inside the `utils` folder.
 
This might be a bit obvious, but it's important.
 
## Starting the website
 
1. Make sure you are inside the `aca-website` directory.
2. Run `npm install` to install the dependencies (only needed the first time, or when dependencies change).
3. Run `npm run dev` to start the server.

Alternatively, run `start.bat`, which starts all three branches after installing the dependencies.
 
You can then view the website at the address shown in the terminal. The default is http://localhost:5173/.
 
## Other
 
If any questions come up, ask the team!
 