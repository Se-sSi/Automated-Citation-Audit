import "./generatedValues.css"

// The saved data that is generated
// flag - if the value is correct / incorrect for that row.
const ROWS = [
    { label: "Name", field: "name" },
    { label: "Source", field: "source" },
    { label: "Author", field: "authors", flag: "correctAuthorsBool" },
    { label: "Correct Authors", field: "correctAuthors", showWhenFalse: "correctAuthorsBool" },
    { label: "Year", field: "year", flag: "correctYearBool" },
    { label: "Correct Year", field: "correctYear", showWhenFalse: "correctYearBool" }
]

const FLAG_SYMBOL = { true: "✓", false: "✕" }
const FLAG_TEXT = { true: "Tool: correct", false: "Tool: incorrect" }

// null, undefined, "" and [] are shown as "empty", so they are not counted as "changed"
function normalize(value) {
    if (value === null || value === undefined) return ""
    if (Array.isArray(value)) {
        return value.map((v) => v.trim()).filter(Boolean).join(", ")
    }
    return String(value).trim()
}

// If the text showed in columnes is not the same as the manual. The generated is showed
function isChanged(row, manual, generated) {
    const manualVal = normalize(manual[row.field])

    const flagVal =
        manual?.[row.showWhenFalse] !== null && manual?.[row.showWhenFalse] !== undefined
            ? manual[row.showWhenFalse]
            : generated[row.showWhenFalse]

    if (row.showWhenFalse && flagVal === false && normalize(generated[row.field]) !== "") {
        return true
    }

    // Nothing was manually entered for this field, so it hasn't changed
    if (manualVal === "") return false

    const generatedVal = normalize(generated[row.field])
    return manualVal !== generatedVal
}

// Shows what the tool generated. Below the normal citation.
function GeneratedValues({ manual, generated, onlyChanged = true }) {
    if (!manual || !generated) return null

    // The values is the same. So we don't show anything
    const changedRows = ROWS.filter((row) => isChanged(row, manual, generated))
    if (changedRows.length === 0) return null

    // If we add a reference manually. We have no generated data to compare with
    const nothingGenerated = ROWS.every((row) => normalize(generated[row.field]) === "")
    if (nothingGenerated) {
        return (
            <div className="reference-generated-container">
                <p className="reference-generated-title">Nothing was extracted</p>
            </div>
        )
    }

    const rows = onlyChanged ? changedRows : ROWS

    return (
        <div className="reference-generated-container">
            <p className="reference-generated-title">Extracted by the tool</p>
            {rows.map((row) => {
                const flag = row.flag ? generated[row.flag] : null
                return (
                    <p className="reference-generated-line" key={row.field}>
                        <strong>{row.label}:</strong> {normalize(generated[row.field]) || "-"}
                        {FLAG_SYMBOL[flag] && (
                            <span
                                className={`reference-generated-flag reference-generated-flag-${flag ? "yes" : "no"}`}
                                title={FLAG_TEXT[flag]}
                            >
                                {FLAG_SYMBOL[flag]}
                            </span>
                        )}
                    </p>
                )
            })}
        </div>
    )
}

export default GeneratedValues
