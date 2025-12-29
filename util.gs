/**
 * Utility functions for data normalization and processing
 */

/**
 * Generate a UUID v4
 * @return {string} UUID
 */
function generateUUID() {
  return Utilities.getUuid();
}

/**
 * Normalize phone number to E.164 format
 * @param {string} phone - Raw phone number
 * @return {string|null} E.164 formatted phone or null if invalid
 */
function normalizePhoneE164(phone) {
  if (!phone || typeof phone !== 'string') {
    return null;
  }
  
  // Remove all non-digit characters
  let digits = phone.replace(/\D/g, '');
  
  // If empty, return null
  if (digits.length === 0) {
    return null;
  }
  
  // Handle US/Canada numbers (10 digits or 11 starting with 1)
  if (digits.length === 10) {
    return '+1' + digits;
  } else if (digits.length === 11 && digits[0] === '1') {
    return '+' + digits;
  }
  
  // For international numbers, assume they start with country code
  // If it doesn't start with +, try to add it
  if (digits.length >= 10 && digits.length <= 15) {
    // If first digit is 0, might be country code - skip for now
    // Otherwise, assume it's a valid international number
    return '+' + digits;
  }
  
  return null;
}

/**
 * Normalize email address
 * @param {string} email - Raw email
 * @return {string|null} Normalized email (lowercase, trimmed) or null
 */
function normalizeEmail(email) {
  if (!email || typeof email !== 'string') {
    return null;
  }
  
  const normalized = email.trim().toLowerCase();
  
  // Basic email validation
  if (normalized.length === 0 || !normalized.includes('@')) {
    return null;
  }
  
  return normalized;
}

/**
 * Normalize name for deduplication
 * @param {string} name - Raw name
 * @return {string} Normalized name (lowercase, trimmed, extra spaces removed)
 */
function normalizeName(name) {
  if (!name || typeof name !== 'string') {
    return '';
  }
  
  return name.trim().toLowerCase().replace(/\s+/g, ' ');
}

/**
 * Parse age text into numeric value
 * @param {string} ageText - Age string like "8 ans", "3.5y", "10"
 * @return {number|null} Numeric age or null if cannot parse
 */
function parseAge(ageText) {
  if (!ageText || typeof ageText !== 'string') {
    return null;
  }
  
  // Remove common suffixes: ans, y, years, year, yrs
  let cleaned = ageText.trim().toLowerCase()
    .replace(/\s*(ans|y|years|year|yrs)\s*/g, '')
    .trim();
  
  // Try to extract first number (handles decimals)
  const match = cleaned.match(/^(\d+\.?\d*)/);
  if (match) {
    const age = parseFloat(match[1]);
    if (!isNaN(age) && age >= 0 && age <= 120) {
      return age;
    }
  }
  
  return null;
}

/**
 * Parse multiple ages from text like "10 and 7", "6,8", "6-7"
 * @param {string} ageText - Age string
 * @return {Array<number>} Array of parsed ages
 */
function parseMultipleAges(ageText) {
  if (!ageText || typeof ageText !== 'string') {
    return [];
  }
  
  const ages = [];
  const separators = [',', ' and ', ' & ', ' + ', ' / ', ';'];
  
  let text = ageText.trim();
  
  // Check for ranges like "6-7" (treat as single age, take first)
  const rangeMatch = text.match(/^(\d+\.?\d*)\s*-\s*(\d+\.?\d*)/);
  if (rangeMatch) {
    const age = parseAge(rangeMatch[1]);
    if (age !== null) {
      return [age];
    }
  }
  
  // Split by separators
  for (const sep of separators) {
    if (text.includes(sep)) {
      const parts = text.split(sep);
      for (const part of parts) {
        const age = parseAge(part.trim());
        if (age !== null) {
          ages.push(age);
        }
      }
      break; // Only split on first matching separator
    }
  }
  
  // If no separator found, try to parse as single age
  if (ages.length === 0) {
    const age = parseAge(text);
    if (age !== null) {
      ages.push(age);
    }
  }
  
  return ages;
}

/**
 * Parse student names from text
 * @param {string} studentText - Student field text
 * @return {Array<string>} Array of student names
 */
function parseStudentNames(studentText) {
  if (!studentText || typeof studentText !== 'string') {
    return [];
  }
  
  // Ignore common non-name tokens
  const ignoreTokens = ['kids', 'n/a', 'na', 'none', 'child', 'children'];
  
  // Split by common separators
  const separators = [',', ' and ', ' & ', ' + ', ' / ', ';'];
  let parts = [studentText];
  
  for (const sep of separators) {
    if (studentText.includes(sep)) {
      parts = studentText.split(sep);
      break;
    }
  }
  
  const names = [];
  for (let part of parts) {
    part = part.trim();
    
    // Skip if empty, numeric-only, or in ignore list
    if (part.length === 0) continue;
    if (/^\d+$/.test(part)) continue; // Numeric only
    if (ignoreTokens.includes(part.toLowerCase())) continue;
    
    names.push(part);
  }
  
  return names;
}

/**
 * Get current timestamp as ISO string
 * @return {string} ISO timestamp
 */
function getCurrentTimestamp() {
  return new Date().toISOString();
}

