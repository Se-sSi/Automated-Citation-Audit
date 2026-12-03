import { useState } from "react"
import "./PDFItem.css"
import ReferencesOutput from "./referencesOutput"

function PDFItem({name= "No name", status = "", statusColor="black"}) {
    const [showingReferences, setShowingReferences] = useState(false)

    function clear(){
        setShowingReferences(false); 
        localStorage.setItem("pdf-name", null); 
        localStorage.removeItem("content");
        localStorage.removeItem("status");
        localStorage.removeItem("activeIds");
        localStorage.removeItem("manual-input");
        localStorage.setItem("saved", true);
    }

    return(
        <>
            {showingReferences && <ReferencesOutput filename={name} exit_func={clear}/>}
            <button className="panel-pdf-container" onClick={() => {
                setShowingReferences(true); 
                localStorage.setItem("pdf-name", name);
                localStorage.setItem("activeIds", JSON.stringify({}));
                localStorage.setItem("manual-input", JSON.stringify({}));
                }}>
                <div className="panel-pdf-name-container">
                    <p>{name}</p>
                </div>
                <div className="panel-pdf-status-container">
                    <p style={{color: statusColor}}>{status}</p>
                </div>
            </button>
        </>
    )
}


export default PDFItem