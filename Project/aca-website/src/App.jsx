import { useState, useCallback, useRef } from 'react';
import './App.css';

// Upload file
function UploadFile({ onFiles }) {
  const inputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);

  const handleDrop = useCallback(
    (e) => {
      e.preventDefault();
      setIsDragging(false);
      const files = Array.from(e.dataTransfer.files).filter((f) => f.type === 'application/pdf');
      if (files.length) onFiles(files);
    },
    [onFiles]
  );

  // Drag and droping square
  return (
    <div
      className={`upload-zone${isDragging ? ' upload-zone--active' : ''}`}
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={handleDrop}
      onClick={() => inputRef.current?.click()}
    >
      <p className="upload-zone__label">Drag or press to upload PDF</p>
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf"
        multiple
        hidden
        onChange={(e) => e.target.files.length && onFiles(Array.from(e.target.files))}
      />
    </div>
  );
}

// Gets PDF
function FileItem({ file }) {
  return (
    <li className="file-item">
      <span className="file-item__name">{file.name}</span>
      <span className="file-item__badge">PDF uploaded</span>
    </li>
  );
}

// Saves files in a list
export default function App() {
  const [files, setFiles] = useState([]);

  const handleFiles = useCallback((newFiles) => {
    const entries = newFiles.map((f) => ({ id: crypto.randomUUID(), name: f.name }));
    setFiles((prev) => [...entries, ...prev]);
  }, []);

  return (
    <div className="app">
      <h1 className="app__title">PDF-analys</h1>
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
