/**
 * Student parsing and deduplication logic
 */

/**
 * Find existing student by parent and normalized name
 * @param {Sheet} studentsSheet - Students sheet
 * @param {string} parentId - Parent ID
 * @param {string} firstName - Student first name
 * @param {string} lastName - Student last name (optional)
 * @return {Object|null} Student object with row index or null
 */
function findExistingStudent(studentsSheet, parentId, firstName, lastName) {
  const headers = getHeaders(studentsSheet);
  const rows = readDataRows(studentsSheet);
  
  const parentIdColIdx = headers.indexOf('parent_id');
  const firstNameColIdx = headers.indexOf('first_name');
  const lastNameColIdx = headers.indexOf('last_name');
  
  if (parentIdColIdx === -1 || firstNameColIdx === -1) {
    return null;
  }
  
  const normalizedFirstName = normalizeName(firstName || '');
  const normalizedLastName = normalizeName(lastName || '');
  
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const rowParentId = row[parentIdColIdx] ? row[parentIdColIdx].toString() : '';
    const rowFirstName = row[firstNameColIdx] ? normalizeName(row[firstNameColIdx].toString()) : '';
    const rowLastName = row[lastNameColIdx] ? normalizeName(row[lastNameColIdx].toString()) : '';
    
    // Must match parent
    if (rowParentId !== parentId) continue;
    
    // Match by normalized first name
    if (normalizedFirstName && rowFirstName === normalizedFirstName) {
      // If both have last names, they must match
      if (normalizedLastName && rowLastName) {
        if (normalizedLastName === rowLastName) {
          return {
            rowIndex: i,
            data: rowToObject(row, headers)
          };
        }
      } else {
        // No last name requirement, match on first name only
        return {
          rowIndex: i,
          data: rowToObject(row, headers)
        };
      }
    }
  }
  
  return null;
}

/**
 * Upsert a student record
 * @param {Sheet} studentsSheet - Students sheet
 * @param {Object} studentData - Student data object
 * @return {string} student_id
 */
function upsertStudent(studentsSheet, studentData) {
  const existing = findExistingStudent(
    studentsSheet,
    studentData.parentId,
    studentData.firstName,
    studentData.lastName
  );
  
  const headers = getHeaders(studentsSheet);
  const now = getCurrentTimestamp();
  
  if (existing) {
    // Update existing student
    const row = existing.data;
    const rowIndex = existing.rowIndex;
    
    const updatedRow = [];
    for (let i = 0; i < headers.length; i++) {
      const header = headers[i];
      let value = row[i] || '';
      
      switch (header) {
        case 'first_name':
          value = studentData.firstName || value || '';
          break;
        case 'last_name':
          value = studentData.lastName || value || '';
          break;
        case 'age_text':
          value = studentData.ageText || value || '';
          break;
        case 'age_years':
          value = studentData.ageYears !== null && studentData.ageYears !== undefined 
            ? studentData.ageYears 
            : (value || '');
          break;
        case 'program_interest':
          value = studentData.programInterest || value || '';
          break;
        case 'updated_at':
          value = now;
          break;
        case 'student_id':
        case 'parent_id':
        case 'created_at':
          // Keep existing
          break;
        default:
          // Keep existing value
          break;
      }
      
      updatedRow.push(value);
    }
    
    updateRow(studentsSheet, rowIndex, updatedRow);
    return row[headers.indexOf('student_id')].toString();
  } else {
    // Create new student
    const studentId = generateUUID();
    const newRow = [];
    
    for (const header of headers) {
      switch (header) {
        case 'student_id':
          newRow.push(studentId);
          break;
        case 'parent_id':
          newRow.push(studentData.parentId || '');
          break;
        case 'first_name':
          newRow.push(studentData.firstName || '');
          break;
        case 'last_name':
          newRow.push(studentData.lastName || '');
          break;
        case 'age_text':
          newRow.push(studentData.ageText || '');
          break;
        case 'age_years':
          newRow.push(studentData.ageYears !== null && studentData.ageYears !== undefined 
            ? studentData.ageYears 
            : '');
          break;
        case 'program_interest':
          newRow.push(studentData.programInterest || '');
          break;
        case 'created_at':
          newRow.push(now);
          break;
        case 'updated_at':
          newRow.push(now);
          break;
        default:
          newRow.push('');
          break;
      }
    }
    
    appendRows(studentsSheet, [newRow]);
    return studentId;
  }
}

/**
 * Parse students from raw intake row
 * Handles multi-age, multi-name cases
 * @param {Object} rawRow - Raw intake row object
 * @return {Array<Object>} Array of student data objects
 */
function parseStudentsFromRawRow(rawRow) {
  const students = [];
  
  const studentText = rawRow['Student'] ? rawRow['Student'].toString().trim() : '';
  const ageText = rawRow['Age'] ? rawRow['Age'].toString().trim() : '';
  const program = rawRow['Program'] ? rawRow['Program'].toString().trim() : '';
  
  // Parse ages
  const ages = parseMultipleAges(ageText);
  
  // Parse names
  const names = parseStudentNames(studentText);
  
  // Determine how many students to create
  let numStudents = Math.max(ages.length, names.length, 1);
  
  // Create students
  for (let i = 0; i < numStudents; i++) {
    let firstName = '';
    let lastName = '';
    let age = null;
    let ageTextForStudent = '';
    
    // Get name
    if (i < names.length) {
      const fullName = names[i].trim();
      const nameParts = fullName.split(/\s+/);
      firstName = nameParts[0] || '';
      if (nameParts.length > 1) {
        lastName = nameParts.slice(1).join(' ');
      }
    } else {
      // Create placeholder name
      firstName = `Student ${i + 1}`;
    }
    
    // Get age
    if (i < ages.length) {
      age = ages[i];
      // For this specific student, try to extract their age from the original text
      if (ages.length > 1) {
        // Try to match this age in the original text
        const ageStr = ages[i].toString();
        if (ageText.includes(ageStr)) {
          // Find the context around this age
          const ageIndex = ageText.indexOf(ageStr);
          const contextStart = Math.max(0, ageIndex - 10);
          const contextEnd = Math.min(ageText.length, ageIndex + ageStr.length + 10);
          ageTextForStudent = ageText.substring(contextStart, contextEnd).trim();
        } else {
          ageTextForStudent = ageStr;
        }
      } else {
        ageTextForStudent = ageText;
      }
    } else if (ageText) {
      // No specific age for this student, but we have age text
      ageTextForStudent = ageText;
      age = parseAge(ageText);
    }
    
    students.push({
      firstName: firstName,
      lastName: lastName,
      ageText: ageTextForStudent,
      ageYears: age,
      programInterest: program
    });
  }
  
  return students;
}

/**
 * Get student by ID
 * @param {Sheet} studentsSheet - Students sheet
 * @param {string} studentId - Student ID
 * @return {Object|null} Student object or null
 */
function getStudentById(studentsSheet, studentId) {
  const headers = getHeaders(studentsSheet);
  const rows = readDataRows(studentsSheet);
  
  const studentIdColIdx = headers.indexOf('student_id');
  if (studentIdColIdx === -1) return null;
  
  for (const row of rows) {
    if (row[studentIdColIdx] && row[studentIdColIdx].toString() === studentId) {
      return rowToObject(row, headers);
    }
  }
  
  return null;
}

