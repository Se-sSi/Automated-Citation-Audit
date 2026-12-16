/**
 * Compares extracted author names against lookup author names, in any order,
 * to find mismatches. Periods are ignored and single-letter initials are
 * accepted. Comparison is case-sensitive.
 *
 * Each lookup author can only be matched once. The first fitting match is
 * taken, so ambiguous initials can cause a false mismatch.
 *
 * @param {string[]} extractedAuthors - Author names to check.
 * @param {string[]} lookupAuthors - Reference author names to check against.
 * @returns {[number[], number[]]} A two-element array:
 *   [0] indices in extractedAuthors of names with no available match,
 *   [1] indices in lookupAuthors of names not matched by any extracted author.
 */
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
                missingAuthIndex = missingAuthIndex.filter((value) => { return value != j })
                break
            }
        }
        if (!authFound) {
            incorrectAuthIndex.push(i)
        }
    }

    return [incorrectAuthIndex, missingAuthIndex]
}

/**
 * True if the parts are equal, or one is an initial of the other.
 *
 * @param {string} a - A name part.
 * @param {string} b - A name part.
 * @returns {boolean}
 */
function partsMatch(a, b) {
    return a === b || (Math.min(a.length, b.length) === 1 && a[0] === b[0])
}

/**
 * Compares two author names part by part. A single-letter part is treated
 * as an initial and matches any part starting with that letter.
 *
 * The parts of name2 are rotated, so the surname can be first in one name
 * and last in the other. Periods, commas and extra spaces are ignored.
 * Comparison is case-sensitive.
 *
 * @param {string} name1 - The first author name, e.g. "J. D. Walkins".
 * @param {string} name2 - The second author name, e.g. "Walkins Jarren Des".
 * @returns {boolean} True if both names have the same number of parts and
 *     some rotation of name2 matches name1.
 */
function compare2Authors(name1, name2) {
    const parts1 = name1.split(/[.,\s]+/).filter(Boolean)
    const parts2 = name2.split(/[.,\s]+/).filter(Boolean)

    if (parts1.length === 0 || parts1.length !== parts2.length) {
        return false
    }

    return parts2.some((_, i) => {
        // Move the first i parts to the end
        const rotated = [...parts2.slice(i), ...parts2.slice(0, i)]

        return parts1.every((part, j) => partsMatch(part, rotated[j]))
    })
}