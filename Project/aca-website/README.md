
# React + Vite (Comes with vite + react by default)

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and [`typescript-eslint`](https://typescript-eslint.io) in your project.


# Instructions for newcomers (Important)

## Pages

Adding pages is pretty simple with react-router. The pages should be added in "main.jsx" in the router object with the corresponding path and react-object. In case different consistant layouts between pages needs implementing, i.e. a navigation bar, one should modify the layout object.

## Organisational

All components should be kept inside the components folder, all pages should be kept inside the pages folder and all assets (such as images and fonts) should be kept inside the assets folder. Might be a bit obvious, but important.

## Starting website

In order to start the website make sure to first rung ```npm install``` in order to install the dependencies and then all you have to do to run the server is be in aca-website directory and run ```npm run dev```. This should start the website hosting where you can view the website on the displayed address. The default address is: http://localhost:5173.

## Other

If any questions come up, ask the team!