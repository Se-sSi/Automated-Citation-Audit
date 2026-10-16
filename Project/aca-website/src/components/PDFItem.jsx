import { useState } from "react"
import "./PDFItem.css"
import ReferencesOutput from "./referencesOutput"

function PDFItem({name= "No name", status = "", statusColor="black"}) {
    const [showingReferences, setShowingReferences] = useState(false)

    return(
        <>
            {showingReferences && <ReferencesOutput filename={name} exit_func={() => setShowingReferences(false)}/>}
            <button className="panel-pdf-container" onClick={() => setShowingReferences(true)}>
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