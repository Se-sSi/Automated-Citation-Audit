import "./PDFItem.css"

function PDFItem({name= "No name", status = "", statusColor="black"}) {
    return(
        <div className="panel-pdf-container">
            <div className="panel-pdf-name-container">
                <p>{name}</p>
            </div>
            <div className="panel-pdf-status-container">
                <p style={{color: statusColor}}>{status}</p>
            </div>
        </div>
    )
}


export default PDFItem