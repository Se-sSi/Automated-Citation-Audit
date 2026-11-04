import "./sidePanel.css"
import { useState, useEffect } from "react"
import PDFItem from "./PDFItem.jsx"
import wrench_img from "../assets/wrench.png"
import checkmark_img from "../assets/checkmark.png"


// GET API call to the backend to check status
async function checkStatus() {
  const baseUrl = "http://localhost:8000/api/check-status"

  try {
    const res = await fetch(baseUrl);
    if (!res.ok) throw new Error(`HTTP error: ${res.status}`);
    const data = await res.json();
    return data;
  } catch (err) {
    console.error("Fetch failed:", err);
    return;
  }
}


function sidePanel() {
    const [content, setContent] = useState([{name: "loading...", status: "loading..", statusColor: "red", complete: false}])
    const [title, setTitle] = useState("Unprocessed PDFs")
    const [showComplete, setShowComplete] = useState(false)

    // useEffect that checks for status update every 10s. // NOTE: Created by AI  
    useEffect(() => {
        let cancelled = false;
        let timeoutId;

        async function poll() {
            const data = await checkStatus();
            if (!cancelled && data) {
                setContent(data);
            }
            if (!cancelled) {
                timeoutId = setTimeout(poll, 10000);
            }
        }

        poll();

        return () => {
            cancelled = true;
            clearTimeout(timeoutId);
        };
    }, []);

    
    // function to change sidepanel page
    function changePage(newTitle) {
        if (newTitle=="Unprocessed PDFs") {
            setTitle("Unprocessed PDFs")
            setShowComplete(false)
        } else if (newTitle=="Processed PDFs") {
            setTitle("Processed PDFs")
            setShowComplete(true)
        }
    }


    // SidePanel jsx object
    return(
        <div className="side-panel-container">
            <div className="side-panel-main-container">
                <div className="side-panel-title-container">
                    <h1>{title}</h1>
                </div>
                <div className="side-panel-content-container">
                    {content
                        .filter(item => item.complete === showComplete)
                        .map((item) => {
                        return (
                            <PDFItem
                            key={item.name}
                            name={item.name}
                            status={item.status}
                            statusColor={item.statusColor}
                            />
                        ) 
                    })}
                </div>
            </div>
            <div className="side-panel-icon-container">
                <button className="side-panel-icon-button" onClick={() => changePage("Unprocessed PDFs")}>
                    <img className="side-panel-icon-image" src={wrench_img} alt="" />
                </button>
                <button className="side-panel-icon-button" onClick={() => changePage("Processed PDFs")}>
                    <img className="side-panel-icon-image" src={checkmark_img} alt="" />
                </button>
            </div>
        </div>
    )
}

export default sidePanel