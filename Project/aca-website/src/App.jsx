import { useState, useCallback, useRef } from 'react';
import './App.css';
import SidePanel from "./components/sidePanel.jsx"

// Sends data to backend
async function sendData() {
  let filesElement = document.querySelector("#myfile");
  const formData = new FormData();
  for (const file of filesElement.files) {
    formData.append("files", file);
  }

  const response = await fetch("http://127.0.0.1:8000/api/upload", {
    method: 'POST',
    body: formData
  });

  let data = await response.json();
  return data;
}


// File states for the user
const STATUS_LABELS = {
  loading: 'uploading...',
  uploaded: 'uploaded',
  error: 'Error with uploading',
};


// Upload file
function UploadFile({ onFiles }) {
  const inputRef = useRef(null); // File input reference
  const [isDragging, setIsDragging] = useState(false); // Check if user is draging file

  // When an object is relased into the square, check what kind of event it is
  const handleDrop = useCallback(
    (e) => {
      e.preventDefault();
      setIsDragging(false);
      const files = Array.from(e.dataTransfer.files).filter((f) => f.type === 'application/pdf'); // Accept only pdf
      if (!files.length) return;

      const dt = new DataTransfer();
      files.forEach((f) => dt.items.add(f));
      inputRef.current.files = dt.files;

      onFiles(files);
    },
    [onFiles]
  );


  // Handle the files and sends them to App()
  const handleChange = useCallback(
    (e) => {
      if (e.target.files.length) onFiles(Array.from(e.target.files));
    },
    [onFiles]
  );


  // Drag and droping square
  return (
    <div
      // Draging the file
      className={`upload-zone${isDragging ? ' upload-zone-active' : ''}`}
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={handleDrop}
      // Clicking the file
      onClick={() => inputRef.current?.click()}

    // Upload square
    >
      <p className="upload-zone-label">Drop PDF or klick to upload</p>
      <input
        id="myfile"
        ref={inputRef}
        type="file"
        accept="application/pdf"
        multiple
        hidden
        onChange={handleChange}
      />
    </div>
  );
}


// Gets PDF files and shows them
function FileItem({ file }) {
  return (
    <li className="file-item">
      <span className="file-item-name">{file.name}</span>
      <span className={`file-item-badge file-item-badge${file.status}`}>
        {STATUS_LABELS[file.status]}
      </span>
    </li>
  );
}


// API function call for getting results back
async function checkResults(filenames) {
  const baseUrl = "http://localhost:8000/api/check-results"

  const params = new URLSearchParams();
  filenames.forEach((name) => params.append("filenames", name));

  try {
    const res = await fetch(`${baseUrl}?${params}`);
    if (!res.ok) throw new Error(`HTTP error: ${res.status}`);
    const data = await res.json();
    console.log(data);
  } catch (err) {
    console.error("Fetch failed:", err);
  }
}


// Saves files in a list
export default function App() {
  const [files, setFiles] = useState([]); // files contain all the files such as their id, name and status

  const handleFiles = useCallback((newFiles) => {

    // Check so you can't upload the same file twice
    const uniqueFiles = newFiles.filter(
      (newFile) => !files.some((file) => file.name === newFile.name)
    );

    if (!uniqueFiles.length) return;


    const entries = uniqueFiles.map((f) => ({
      id: crypto.randomUUID(),
      name: f.name,
      status: 'loading'
    }));
    setFiles((prev) => [...entries, ...prev]);

    const entryIds = new Set(entries.map((e) => e.id)); // Gives each file an ID so file status can be changed later

    sendData()
      // Go through all files, if it's the one last uploaded, change the status, otherwise ignore it
      .then(() => {
        setFiles((prev) => prev.map((f) => (entryIds.has(f.id) ? { ...f, status: 'uploaded' } : f)));
      })
      // If uppload failed, check the one last uploaded, change the status, otherwise ignore it
      .catch(() => {
        setFiles((prev) => prev.map((f) => (entryIds.has(f.id) ? { ...f, status: 'error' } : f)));
      });
  }, [files]);


  // Render App to the screen
  return (
    <>
      <SidePanel title="Unprocessed PDFs" content={["", ""]}/>
      <div className="app">
        <h1 className="app-title">Audit Citation</h1>
        <UploadFile onFiles={handleFiles} />
        {files.length > 0 && (
          <ul className="file-list">
            {files.map((f) => (
              <FileItem key={f.id} file={f} />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
