import "./generatedValues.css"
import "./generatedHint.css"
import { COLORS } from "../utils/constants.js"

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

const TOOL_ROWS = ROWS.filter((row) => !row.showWhenFalse)
const LOOKUP_ROWS = ROWS.filter((row) => Boolean(row.showWhenFalse))

const FLAG_SYMBOL = { true: "✓", false: "✕" }
const FLAG_TEXT = { true: "Tool: correct", false: "Tool: incorrect" }

// Normalizes arrays and strings so both can be compared and rendered safely
export function toAuthorArray(authors) {
    if (!authors) return []
    if (Array.isArray(authors)) {
        return authors.map((a) => String(a).trim()).filter(Boolean)
    }
    return String(authors)
        .split(",")
        .map((a) => a.trim())
        .filter(Boolean)
}

function normalize(value) {
    if (value === null || value === undefined) return ""
    if (Array.isArray(value)) {
        return value.map((v) => String(v).trim()).filter(Boolean).join(", ")
    }
    return String(value).trim()
}

export function compare2Authors(name1, name2) {
    name1 = name1.replaceAll(".", "")
    name2 = name2.replaceAll(".", "")
    name1 = name1.split(" ")
    name2 = name2.split(" ")

    // Initial checks
    if (name1.length != name2.length) {
        return false
    }

    if (name1.includes("") || name2.includes("")) {
        return false
    }

    for (let i = 0; i < name1.length; i++) {
        let match = false
        if ((name1[i].length == 1 || name2[i].length == 1) && name1[i][0] == name2[i][0]) {
            match = true
        } else if (name1[i] == name2[i]) {
            match = true
        }

        if (!match) {
            return false
        }
    }

    return true
}

export function mismatchedAuthors(extractedAuthors, lookupAuthors) {
    let incorrectAuthIndex = []
    let missingAuthIndex = []

    for (let i = 0; i < lookupAuthors.length; i++) {
        missingAuthIndex.push(i)
    }

    for (let i = 0; i < extractedAuthors.length; i++) {
        let authFound = false
        for (let j = 0; j < lookupAuthors.length; j++) {
            if (missingAuthIndex.includes(j) && compare2Authors(extractedAuthors[i], lookupAuthors[j])) {
                authFound = true
                missingAuthIndex = missingAuthIndex.filter((value) => value != j)
                break
            }
        }
        if (!authFound) {
            incorrectAuthIndex.push(i)
        }
    }

    return [incorrectAuthIndex, missingAuthIndex]
}

// Orange when partially right, red when all authors are wrong, green when all right
export function getAuthorLabelColor(authors, correctAuthors, correctAuthorsBool) {
    if (correctAuthorsBool === true) return COLORS.ok
    if (correctAuthorsBool !== false) return COLORS.unknown

    const extracted = toAuthorArray(authors)
    const lookup = toAuthorArray(correctAuthors)

    if (extracted.length === 0 || lookup.length === 0) {
        return COLORS.bad
    }

    const [incorrect] = mismatchedAuthors(extracted, lookup)
    if (incorrect.length < extracted.length) {
        return COLORS.warning
    }

    return COLORS.bad
}

// Read-only author list with mismatches struck through in red
export function AuthorsText({ authors, correctAuthors, correctAuthorsBool, showMissing = true }) {
    const extracted = toAuthorArray(authors)
    const lookup = toAuthorArray(correctAuthors)

    if (correctAuthorsBool !== false) {
        return <span>{extracted.join(", ") || "-"}</span>
    }

    // If marked incorrect without lookup data, mark all extracted authors as mismatched
    if (lookup.length === 0) {
        return (
            <span>
                {extracted.length === 0 && "-"}
                {extracted.map((author, i) => (
                    <span key={i}>
                        {i > 0 && ", "}
                        <span className="author-mismatch">{author}</span>
                    </span>
                ))}
            </span>
        )
    }

    const [incorrect, missing] = mismatchedAuthors(extracted, lookup)

    return (
        <span>
            {extracted.length === 0 && "-"}
            {extracted.map((author, i) => (
                <span key={i}>
                    {i > 0 && ", "}
                    <span className={incorrect.includes(i) ? "author-mismatch" : undefined}>
                        {author}
                    </span>
                </span>
            ))}
            {showMissing && missing.length > 0 && (
                <span className="author-missing">
                    {" "}(missing: {missing.map((i) => lookup[i]).join(", ")})
                </span>
            )}
        </span>
    )
}

// Read-only year display with red strikethrough when year is incorrect
export function YearText({ year, correctYear, correctYearBool, showCorrect = true }) {
    const extracted = normalize(year)
    const lookup = normalize(correctYear)

    if (correctYearBool !== false) {
        return <span>{extracted || "-"}</span>
    }

    return (
        <span>
            {extracted || "-"}
            {showCorrect && lookup !== "" && lookup !== extracted && (
                <span className="value-missing">
                    {" "}(correct: {lookup})
                </span>
            )}
        </span>
    )
}

function isChanged(row, manual, generated) {
    const manualVal = normalize(manual[row.field])

    const flagVal =
        manual?.[row.showWhenFalse] !== null && manual?.[row.showWhenFalse] !== undefined
            ? manual[row.showWhenFalse]
            : generated[row.showWhenFalse]

    if (row.showWhenFalse && flagVal === false && normalize(generated[row.field]) !== "") {
        return true
    }

    if (manualVal === "") return false

    const generatedVal = normalize(generated[row.field])
    return manualVal !== generatedVal
}

function nothingGenerated(generated) {
    return ROWS.every((row) => normalize(generated[row.field]) === "")
}

function renderFlag(flag) {
    if (!FLAG_SYMBOL[flag]) return null
    return (
        <span
            className={`reference-generated-flag reference-generated-flag-${flag ? "yes" : "no"}`}
            title={FLAG_TEXT[flag]}
        >
            {FLAG_SYMBOL[flag]}
        </span>
    )
}

export function GeneratedHint({ item, fields }) {
    const manual = item?.metaData
    const generated = item?.genMetaData
    if (!manual || !generated || nothingGenerated(generated)) return null

    return (
        <>
            {fields.map((field) => {
                const row = ROWS.find((r) => r.field === field)
                if (!row || !isChanged(row, manual, generated)) return null

                const isLookup = Boolean(row.showWhenFalse)
                const flag = row.flag ? generated[row.flag] : null
                return (
                    <p className={`generated-hint${isLookup ? " generated-hint-lookup" : ""}`} key={field}>
                        <span className="generated-hint-label">
                            {isLookup ? "Correct (lookup):" : "Tool extracted:"}
                        </span>{" "}
                        <span className="generated-hint-value">{normalize(generated[field]) || "-"}</span>
                        {renderFlag(flag)}
                    </p>
                )
            })}
        </>
    )
}

// Always shown below each reference: Lookup data on the left, Tool-generated data on the right.
function GeneratedValues({ manual, generated }) {
    if (!manual || !generated) return null

    if (nothingGenerated(generated)) {
        return (
            <div className="reference-generated-container">
                <p className="reference-generated-title">Nothing was extracted</p>
            </div>
        )
    }

    return (
        <div className="reference-generated-container reference-generated-columns">
            <div className="reference-generated-column reference-lookup-column">
                <p className="reference-generated-title">Lookup</p>
                {LOOKUP_ROWS.map((row) => {
                    const flag = row.showWhenFalse ? generated[row.showWhenFalse] : null
                    return (
                        <p className="reference-generated-line" key={row.field}>
                            <strong>{row.label}:</strong> {normalize(generated[row.field]) || "-"}
                            {renderFlag(flag)}
                        </p>
                    )
                })}
            </div>

            <div className="reference-generated-column reference-tool-column">
                <p className="reference-generated-title">Extracted by the tool</p>
                {TOOL_ROWS.map((row) => {
                    const flag = row.flag ? generated[row.flag] : null
                    const labelColor =
                        row.field === "authors"
                            ? getAuthorLabelColor(generated.authors, generated.correctAuthors, generated.correctAuthorsBool)
                            : row.field === "year"
                                ? (generated.correctYearBool === true ? COLORS.ok : generated.correctYearBool === false ? COLORS.bad : undefined)
                                : undefined

                    return (
                        <p className="reference-generated-line" key={row.field}>
                            <strong style={labelColor ? { color: labelColor } : undefined}>{row.label}:</strong>{" "}
                            {row.field === "authors" ? (
                                <AuthorsText
                                    authors={generated.authors}
                                    correctAuthors={generated.correctAuthors}
                                    correctAuthorsBool={generated.correctAuthorsBool}
                                    showMissing={false}
                                />
                            ) : row.field === "year" ? (
                                <YearText
                                    year={generated.year}
                                    correctYear={generated.correctYear}
                                    correctYearBool={generated.correctYearBool}
                                    showCorrect={false}
                                />
                            ) : (
                                normalize(generated[row.field]) || "-"
                            )}
                            {renderFlag(flag)}
                        </p>
                    )
                })}
            </div>
        </div>
    )
}

export default GeneratedValues