import { useState } from 'react'
import heroImg from './assets/hero.png'
import reactLogo from './assets/react.svg'
import viteLogo from './assets/vite.svg'
import './App.css'




async function sendData() {
  let filesElement = document.querySelector("#myfile");
  const formData  = new FormData();  
  for (const file of filesElement.files) {
      formData.append("files", file);
    }

    const response = await fetch("http://127.0.0.1:8000/api/upload", {
      method: 'POST',
      body: formData
    });
    
    let data = await response.json();
    alert(data["filenames"]);
}

function App() {
  const [count, setCount] = useState(0)

  return (
    <>
      <section id="center">
        <div className="hero">
          <img src={heroImg} className="base" width="170" height="179" alt="" />
          <img src={reactLogo} className="framework" alt="React logo" />
          <img src={viteLogo} className="vite" alt="Vite logo" />
        </div>
        <div>
          <h1>Automated Citation Audit</h1>
          <p>
            <label for="myfile">Upload PDFs:  </label>
            <input type="file" id="myfile" name="myfile" multiple={true} className="pdf-upload" lang='en' accept='pdf'></input>
            <input type='button' className = "counter" value={"send"} onClick={sendData}></input>
          </p>
        </div>
      </section>
    </>
  )
}

export default App
