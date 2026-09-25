import { useState, useCallback, useRef } from 'react';
// useSate - Saves information between renders
// useCallback - Saves functions between renders so it dosen't recreate a function each render
// useRef - Saves values between renders, direct use of HTML elements
import './App.css';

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


  // Handel the files and sends them to App()
  const handleChange = useCallback(
    (e) => {
      if (e.target.files.length) onFiles(Array.from(e.target.files));
      //e.target.value = ''; // NOTE: (Might need to be checked). Right know same PDF file can be uploaded more then one time
    },
    [onFiles]
  );


   // Drag and droping square
  return (
    <div
    // Draging the file
      className={`upload-zone${isDragging ? ' upload-zone--active' : ''}`}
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
      <p className="upload-zone__label">Drop PDF or klick to upload</p>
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

// Gets PDF files and Shows them
function FileItem({ file }) {
  return (
    <li className="file-item">
      <span className="file-item__name">{file.name}</span>
      <span className={`file-item__badge file-item__badge--${file.status}`}>
        {STATUS_LABELS[file.status]}
      </span>
    </li>
  );
}

// Saves files in a list
export default function App() {
  const [files, setFiles] = useState([]); // files contains all the files such as thoer id, name and status

    const handleFiles = useCallback((newFiles) => {

      // Check so you can't upload the same file twice
        const uniqueFiles = newFiles.filter(
      (newFile) => !files.some((file) => file.name === newFile.name)
    );

    if (!uniqueFiles.length) return;


    const entries = uniqueFiles.map((f) => ({ 
    id: crypto.randomUUID(), 
    name: f.name, 
    status: 'loading' }));
    setFiles((prev) => [...entries, ...prev]);

    const entryIds = new Set(entries.map((e) => e.id)); // Gives each file an ID so file statis can be changed later

    sendData()
    // Go through all files, If it's the one last uploaded, change the status, otherwise ignore it
      .then(() => {
        setFiles((prev) => prev.map((f) => (entryIds.has(f.id) ? { ...f, status: 'uploaded' } : f)));
      })
    // If uppload failed, Check the one last uploaded, change the status, otherwise ignore it
      .catch(() => {
        setFiles((prev) => prev.map((f) => (entryIds.has(f.id) ? { ...f, status: 'error' } : f)));
      });
  }, [files]);


  // Render App to the screen
  return (
    <div className="app">
      <h1 className="app__title">Audit Citation</h1>
      <UploadFile onFiles={handleFiles} />
      {files.length > 0 && (
        <ul className="file-list">
          {files.map((f) => (
            <FileItem key={f.id} file={f} />
          ))}
        </ul>
      )}
    </div>
  );
}
