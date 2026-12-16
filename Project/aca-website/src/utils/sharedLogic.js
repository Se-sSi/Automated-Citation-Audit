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
 * Compares two author names part by part, splitting on single spaces.
 * A single-letter part is treated as an initial and matches any part
 * starting with that letter. This applies to every part, including the
 * last name.
 *
 * Periods are removed before comparing. Comparison is case-sensitive.
 * Names with leading, trailing or repeated spaces never match.
 *
 * @param {string} name1 - The first author name, e.g. "J. D. Walkins".
 * @param {string} name2 - The second author name, e.g. "Jarren Des Walkins".
 * @returns {boolean} True if both names have the same number of parts and
 *     every pair matches exactly or by initial, otherwise false.
*/
function compare2Authors(name1, name2) {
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