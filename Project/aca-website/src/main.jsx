import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter } from 'react-router';
import { RouterProvider } from 'react-router/dom'
import './index.css'
import App from './App.jsx'
import Layout from './components/layout.jsx'

const router = createBrowserRouter([
  {
    path:"/",
    element:<Layout/>,
    children: [
      // Any new pages should be added here
      { path: "/", element: <App /> },
    ]

  },
])

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <RouterProvider router={router}/>
  </StrictMode>,
)
