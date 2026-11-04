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


// API function call for saving the reference list (POST /api/save-reference-list)
// Takes the file name and the list directly instead of reading them from localStorage
async function saveReferenceList(filename, references) {
    const baseUrl = "http://localhost:8000/api/save-reference-list"
    const formData = new FormData();
    formData.append("pdf", filename);
    formData.append("reference_list", JSON.stringify(references));
    try {
        const res = await fetch(baseUrl, {
            method: "POST",
            body: formData
        });
        if (!res.ok) throw new Error(`HTTP error: ${res.status}`);
        localStorage.setItem("saved", true);
    } catch (err) {
        console.error("Fetch failed:", err);
        alert("Could not save the reference list");
    }
}


// An empty metadata block, used when adding a reference manually
const EMPTY_META = {
    name: "",
    authors: "",
    correctAuthors: null,
    year: "",
    correctYear: null,
    source: ""
}


function hasContent(meta) {
    return !!meta && !!(meta.name || meta.authors || meta.year || meta.source);
}


// Decides which block (metaData or genMetaData) is shown and edited.
// genMetaData is only used if metaData is empty and genMetaData has content.
// A manually added reference (both empty) is edited in metaData.
function getActiveKey(item) {
    return !hasContent(item.metaData) && hasContent(item.genMetaData) ? "genMetaData" : "metaData";
}


// Helper function that decides the color of the references
function getStatusTitleColor(source, correctAuthors, correctYear) {
    if (!source) return "red";
    if (correctAuthors === true && correctYear === true) return "var(--accent)";
    return "orange";
}


// null = not reviewed (gray), true = correct (green), false = incorrect (red)
function flagColor(value) {
    if (value === true) return "green";
    if (value === false) return "red";
    return "gray";
}


// Plain text normally, an input field in edit mode
function EditableText({ value, editMode, placeholder, onChange }) {
    if (!editMode) return <span>{value || "-"}</span>;
    return (
        <input
            className="reference-input"
            value={value ?? ""}
            placeholder={placeholder}
            onChange={(e) => onChange(e.target.value)}
        />
    );
}


// Two buttons for correct / not correct. Clicking the active one again resets to null.
function CorrectToggle({ value, onChange }) {
    return (
        <span className="correct-toggle">
            <button
                type="button"
                className={value === true ? "correct-toggle-active-yes" : ""}
                onClick={() => onChange(value === true ? null : true)}
            >✓</button>
            <button
                type="button"
                className={value === false ? "correct-toggle-active-no" : ""}
                onClick={() => onChange(value === false ? null : false)}
            >✗</button>
        </span>
    )
}


// This is a reference jsx object inside the references window
function ReferenceItem({ item, editMode, onFieldChange }) {
    const meta = item[getActiveKey(item)];

    return (
        <div className="reference-output-container">
            <div className="reference-output-name-container">
                <p className="reference-line">
                    <strong style={{ color: getStatusTitleColor(meta.source, meta.correctAuthors, meta.correctYear) }}>
                        {item.id}
                    </strong>
                    <span>:</span>
                    <EditableText
                        value={meta.name}
                        editMode={editMode}
                        placeholder="Name"
                        onChange={(v) => onFieldChange(item.id, "name", v)}
                    />
                </p>
            </div>
            <div className="reference-output-metadata-container">
                <p className="reference-line">
                    <strong className="reference-label" style={{ color: meta.source ? "green" : "red" }}>Source</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.source}
                        editMode={editMode}
                        placeholder="Source"
                        onChange={(v) => onFieldChange(item.id, "source", v)}
                    />
                </p>
                <p className="reference-line">
                    <strong className="reference-label" style={{ color: flagColor(meta.correctAuthors) }}>Author</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.authors}
                        editMode={editMode}
                        placeholder="Authors"
                        onChange={(v) => onFieldChange(item.id, "authors", v)}
                    />
                    {editMode && (
                        <CorrectToggle
                            value={meta.correctAuthors}
                            onChange={(v) => onFieldChange(item.id, "correctAuthors", v)}
                        />
                    )}
                </p>
                <p className="reference-line">
                    <strong className="reference-label" style={{ color: flagColor(meta.correctYear) }}>Year</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.year}
                        editMode={editMode}
                        placeholder="Year"
                        onChange={(v) => onFieldChange(item.id, "year", v)}
                    />
                    {editMode && (
                        <CorrectToggle
                            value={meta.correctYear}
                            onChange={(v) => onFieldChange(item.id, "correctYear", v)}
                        />
                    )}
                </p>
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
function ReferencesOutput({ filename = "No_name.pdf", exit_func }) {
    const [localStorageValue, setLocalStorageValue] = UseLocalStorage("content", []);
    const [editMode, setEditMode] = useState(false);

    // Adds an empty reference at the end and switches to edit mode so it can be filled in
    function add_empty_reference() {
        setEditMode(true);
        setLocalStorageValue((prev) => [
            ...prev,
            {
                id: `r${prev.length + 1}`,
                metaData: { ...EMPTY_META },
                genMetaData: { ...EMPTY_META }
            }
        ]);
        localStorage.setItem("saved", false);
    }

    // Updates one field in the active metadata block of one reference
    function handleFieldChange(refId, field, value) {
        setLocalStorageValue((prev) =>
            prev.map((item) => {
                if (item.id !== refId) return item;
                const key = getActiveKey(item);
                return { ...item, [key]: { ...item[key], [field]: value } };
            })
        );
        localStorage.setItem("saved", false);
    }

    // function to fetch content on initial run
    useEffect(() => {
        let cancelled = false;
        // Clear the previous PDF's references so they are not shown for this one
        setLocalStorageValue([]);
        localStorage.setItem("saved", true);
        checkResults([filename]).then((result) => {
            console.log(result)
            if (!cancelled && result?.length > 0) {
                // Serealization to store in local storage so that re-rendering works
                setLocalStorageValue(result[0].references);
            }
        });
        return () => { cancelled = true; };
    }, [filename]);

    // Counted locally so it updates while editing
    const validated = localStorageValue.filter((item) => {
        const m = item[getActiveKey(item)];
        return m.correctAuthors === true && m.correctYear === true;
    }).length;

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
                        <p>{validated}/{localStorageValue.length}</p>
                        <button className="references-close-button" onClick={() => {
                            if(localStorage.getItem("saved") == 'true')
                                exit_func();
                            else if(confirm("Unsaved changes, proceed?")){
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
                            item={item}
                            editMode={editMode}
                            onFieldChange={handleFieldChange}
                        />
                    ))}
                </div>
            <div className="references-button-container">
                <div className="references-button" title="Save" onClick={() => saveReferenceList(filename, localStorageValue)}>
                    <img src="/src/assets/save-icon.svg"></img>
                </div>
                <div
                    className={`references-button${editMode ? " references-button-active" : ""}`}
                    title={editMode ? "Leave edit mode" : "Edit"}
                    onClick={() => setEditMode((prev) => !prev)}
                >
                    <img src="/src/assets/pen.svg"></img>
                </div>
                <div className="references-button" title="Add reference" onClick={add_empty_reference}>
                    <img src="/src/assets/plus.svg"></img>
                </div>
            </div>

            </div>
        </div>
    )
}

export default ReferencesOutput;
