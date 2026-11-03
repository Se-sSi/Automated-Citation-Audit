import "./referencesOutput.css"
import { useState, useEffect } from "react"
import x_img from "../assets/x.svg"


// API function call for getting results back
async function checkResults(filenames) {
    const baseUrl = "http://localhost:8000/api/check-results"

    const params = new URLSearchParams();
    filenames.forEach((name) => params.append("filenames", name));

    try {
        const res = await fetch(`${baseUrl}?${params}`);
        if (!res.ok) throw new Error(`HTTP error: ${res.status}`);
        const data = await res.json();
        return data;
    } catch (err) {
        console.error("Fetch failed:", err);
    }
}


async function saveReferenceList() {
    const baseUrl = "http://localhost:8000/api/save-reference-list"
    const pdf = localStorage.getItem("pdf-name");
    const content = localStorage.getItem("content");
    const formData = new FormData();
    formData.append("pdf", pdf);
    formData.append("reference_list", content);
    try {
        const res = await fetch(`${baseUrl}`, {
            method: "POST",
            body: formData
        });
        if (!res.ok) throw new Error(`HTTP error: ${res.status}`);
        localStorage.setItem("saved", true);
    } catch (err) {
        console.error("Fetch failed:", err);
    }
}


// Helper function that decides the color of the references
function getStatusTitleColor(source, correctAuthors, correctYear) {
    if (source === "-") return "red";
    if (correctAuthors && correctYear) return "var(--accent)";
    return "orange";
}


// This is a reference jsx object inside the references window
function ReferenceItem(
    {
        id = "r0", 
        name = "No name", 
        source = "-", 
        author = "-", 
        correctAuthors = false, 
        year = "-",
        correctYear = false
    }){

    return(
        <div className="reference-output-container">
            <div className="reference-output-name-container">
                <p><strong style={{color: getStatusTitleColor(source, correctAuthors, correctYear)}}>{id}</strong>: {name}</p>
            </div>
            <div className="reference-output-metadata-container">
                <p><strong style={{color: (source == "-" ? "red": "green")}}>Source</strong> : {source}</p>
                <p><strong style={{color: (correctAuthors ? "green": "red")}}>Author</strong> : {author}</p>
                <p><strong style={{color: (correctYear ? "green": "red")}}>Year</strong> : {year}</p>
            </div>
        </div>
    )
}


// This is a custom hook for synchronazation with localstorage
// https://www.geeksforgeeks.org/reactjs/managing-local-storage-session-storage-using-react-hooks/
export const UseLocalStorage = (key, initialValue) => {
    const [value, setValue] = useState(() => {
        const storedValue = localStorage.getItem(key);
        if (storedValue){
            return JSON.parse(storedValue)
        }
        return initialValue;
    });
    useEffect(() => {
        localStorage.setItem(key, JSON.stringify(value));
    }, [key, value]);

    return [value, setValue];
};

// This is the jsx component for the references window
function ReferencesOutput({filename = "No_name.pdf", exit_func}) {
    const [localStorageValue, setLocalStorageValue] = UseLocalStorage("content", []);
    const [status, setStatus] = UseLocalStorage("status", "0/0");
    
    function add_empty_reference(){
        let content = JSON.parse(localStorage.getItem("content"));
        let toAdd = {}
        toAdd["id"] = `r${content.length + 1}`;
        toAdd["metaData"] = {"name": "","authors": "","correctAuthors": null, "year": "","correctYear": null,"source": ""}
        toAdd["genMetaData"] = {"name": "","authors": "","correctAuthors": null,"year": "","correctYear": null,"source": ""}
        content.push(toAdd);
        setLocalStorageValue(content);

        const statusCharArray = status.split("/");
        console.log(statusCharArray);
        setStatus(`${statusCharArray[0]}/${parseInt(statusCharArray[1]) + 1}`);

        localStorage.setItem("saved", false);
    }

    // function to fetch content on initial run
    useEffect(() => {
        let cancelled = false;
        checkResults([filename]).then((result) => {
            console.log(result)
            if (!cancelled && result?.length > 0) {
                // Serealization to store in local storage so that re-rendering works
                setLocalStorageValue(result[0].references);
                setStatus(`${result[0].amountRefValidated}/${result[0].references.length}`)
                localStorage.setItem("saved", true);
            
            }
        });
        return () => { cancelled = true; };
    }, [filename]);


    console.log(localStorageValue);
    return(
        <div className="references-blur-container">
            <div className="references-container references-container-bg">
                <div className="references-titlebar-container"/>
            </div>
            <div className="references-container">
                <div className="references-titlebar-container">
                    <div className="references-title-container">
                        <p>{filename}</p>
                    </div>
                    <div className="right-corner-container">
                        <p>{status}</p>
                        <button className="references-close-button" onClick={() => {
                            if(localStorage.getItem("saved") == 'true')
                                exit_func();
                            else if(confirm("Unsaved chnages, proceed?")){
                                exit_func();
                            }
                        }}>
                            <img src={x_img} alt="" />
                        </button>
                    </div>
                </div>
                {localStorageValue.length == 0 ? (
                <div className="missing-reference-list">
                    <div>
                    Reference list has not been generated yet
                    </div>
                </div>) 
                : null       
                }
                <div className="references-content-container">
                    {localStorageValue.map((item) => (
                        <ReferenceItem 
                        key={item.id}
                        id={item.id}
                        name={item.metaData.name || item.genMetaData.name || undefined}
                        source={item.metaData.source || item.genMetaData.source || undefined}
                        author={item.metaData.authors || item.genMetaData.authors || undefined}
                        year={item.metaData.year || item.genMetaData.year || undefined}
                        correctAuthors={item.metaData.correctAuthors || item.genMetaData.correctAuthors || undefined}
                        correctYear={item.metaData.correctYear || item.genMetaData.correctYear || undefined}
                        />))}
                </div>
            <div className="references-button-container">
                <div className="references-button" onClick={saveReferenceList}>
                    <img src="/src/assets/save-icon.svg"></img>
                </div>
                <div className="references-button" onClick={() => alert("Feature has not been implemented")}>
                    <img src="/src/assets/pen.svg"></img>
                </div>
                <div className="references-button" onClick={add_empty_reference}>
                    <img src="/src/assets/plus.svg"></img>
                </div>
            </div>
                
            </div>
        </div>
    ) 
}

export default ReferencesOutput;