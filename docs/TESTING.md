# Testing Documentation - Phase 1

This document provides test cases for the Phase 1 lead intake processing system.

## Test Setup

Before running tests, ensure:
1. All sheet schemas are initialized (run `initializeSchemas()` or `processNewRawIntake()`)
2. RawIntake sheet exists with required columns
3. Parents, Students, and Subscriptions sheets are created

## Test Case 1: Kevin Shah (Form + Trial)

### RawIntake Input

| Form Name | Submission Date | First Name | Last Name | Email | Number | Student | Age | Program | Language | Postal Code | Lead | Notes | Preferred |
|-----------|----------------|------------|-----------|-------|--------|---------|-----|---------|----------|-------------|------|--------|-----------|
| Trial Booking Form | 2024-01-15 | Kevin | Shah | kevin.shah@example.com | 4165551234 | Kevin | 8 | Piano | English | M5H 2N2 | Yes | Interested in evening lessons | WhatsApp |

### Expected Results

#### Parents Table
- **parent_id**: (UUID)
- **primary_phone_e164**: +14165551234
- **primary_email**: kevin.shah@example.com
- **first_name**: Kevin
- **last_name**: Shah
- **preferred_channel**: WhatsApp
- **language**: English
- **postal_code**: M5H 2N2
- **status**: new

#### Students Table
- **student_id**: (UUID)
- **parent_id**: (matches parent_id from Parents)
- **first_name**: Kevin
- **last_name**: (empty)
- **age_text**: 8
- **age_years**: 8
- **program_interest**: Piano

#### Subscriptions Table
- **subscription_id**: (UUID)
- **student_id**: (matches student_id from Students)
- **type**: trial (because "Trial" is in Form Name)
- **status**: trial_booked
- **instrument_or_program**: Piano
- **source_form_name**: Trial Booking Form
- **source_submission_date**: 2024-01-15
- **source_intake_id**: (matches intake_id from RawIntake)
- **notes**: Interested in evening lessons

### Verification Steps
1. Run `processNewRawIntake()`
2. Verify one parent record created
3. Verify one student record created
4. Verify one subscription record created with type="trial"
5. Verify RawIntake row marked as processed

---

## Test Case 2: Claire Bascunana (Form + Trial)

### RawIntake Input

| Form Name | Submission Date | First Name | Last Name | Email | Number | Student | Age | Program | Language | Postal Code | Lead | Notes | Preferred |
|-----------|----------------|------------|-----------|-------|--------|---------|-----|---------|----------|-------------|------|--------|-----------|
| Trial Registration | 2024-01-20 | Claire | Bascunana | claire.b@example.com | +1 (514) 555-9876 | Claire | 10 ans | Violin | French | H3A 1B1 | Yes | Prefers weekends | SMS |

### Expected Results

#### Parents Table
- **parent_id**: (UUID)
- **primary_phone_e164**: +15145559876
- **primary_email**: claire.b@example.com
- **first_name**: Claire
- **last_name**: Bascunana
- **preferred_channel**: SMS
- **language**: French
- **postal_code**: H3A 1B1
- **status**: new

#### Students Table
- **student_id**: (UUID)
- **parent_id**: (matches parent_id from Parents)
- **first_name**: Claire
- **last_name**: (empty)
- **age_text**: 10 ans
- **age_years**: 10
- **program_interest**: Violin

#### Subscriptions Table
- **subscription_id**: (UUID)
- **student_id**: (matches student_id from Students)
- **type**: trial (because "Trial" is in Form Name)
- **status**: trial_booked
- **instrument_or_program**: Violin
- **source_form_name**: Trial Registration
- **source_submission_date**: 2024-01-20
- **source_intake_id**: (matches intake_id from RawIntake)
- **notes**: Prefers weekends

### Verification Steps
1. Run `processNewRawIntake()`
2. Verify one parent record created
3. Verify one student record created with age_years=10 (parsed from "10 ans")
4. Verify one subscription record created with type="trial"
5. Verify RawIntake row marked as processed

---

## Test Case 3: Yeshua and Ashkii (Multi-Age, Multi-Student)

### RawIntake Input

| Form Name | Submission Date | First Name | Last Name | Email | Number | Student | Age | Program | Language | Postal Code | Lead | Notes | Preferred |
|-----------|----------------|------------|-----------|-------|--------|---------|-----|---------|----------|-------------|------|--------|-----------|
| Lead Form | 2024-01-25 | Maria | Rodriguez | maria.rodriguez@example.com | 647-555-4567 | Yeshua and Ashkii | 10 and 7 | Guitar | Spanish | L4W 1X1 | Yes | Two children interested | Email |

### Expected Results

#### Parents Table
- **parent_id**: (UUID)
- **primary_phone_e164**: +16475554567
- **primary_email**: maria.rodriguez@example.com
- **first_name**: Maria
- **last_name**: Rodriguez
- **preferred_channel**: Email
- **language**: Spanish
- **postal_code**: L4W 1X1
- **status**: new

#### Students Table
**Student 1:**
- **student_id**: (UUID)
- **parent_id**: (matches parent_id from Parents)
- **first_name**: Yeshua
- **last_name**: (empty)
- **age_text**: (portion of "10 and 7" containing "10")
- **age_years**: 10
- **program_interest**: Guitar

**Student 2:**
- **student_id**: (UUID, different from Student 1)
- **parent_id**: (matches parent_id from Parents)
- **first_name**: Ashkii
- **last_name**: (empty)
- **age_text**: (portion of "10 and 7" containing "7")
- **age_years**: 7
- **program_interest**: Guitar

#### Subscriptions Table
**Subscription 1:**
- **subscription_id**: (UUID)
- **student_id**: (matches Yeshua's student_id)
- **type**: lead_form (no "Trial" in Form Name)
- **status**: lead
- **instrument_or_program**: Guitar
- **source_form_name**: Lead Form
- **source_submission_date**: 2024-01-25
- **source_intake_id**: (matches intake_id from RawIntake)
- **notes**: Two children interested

**Subscription 2:**
- **subscription_id**: (UUID, different from Subscription 1)
- **student_id**: (matches Ashkii's student_id)
- **type**: lead_form
- **status**: lead
- **instrument_or_program**: Guitar
- **source_form_name**: Lead Form
- **source_submission_date**: 2024-01-25
- **source_intake_id**: (same as Subscription 1)
- **notes**: Two children interested

### Verification Steps
1. Run `processNewRawIntake()`
2. Verify one parent record created
3. Verify **two** student records created:
   - Yeshua (age 10)
   - Ashkii (age 7)
4. Verify **two** subscription records created (one per student)
5. Verify both subscriptions have same source_intake_id
6. Verify both subscriptions have type="lead_form" (not trial)
7. Verify RawIntake row marked as processed

---

## Additional Test Scenarios

### Deduplication Test: Same Parent, Different Submission

**Scenario**: Process the same parent (same phone/email) with a different submission.

**Expected**: 
- Only one parent record (existing parent updated)
- New student(s) created if names don't match existing students
- New subscription(s) created (different source_intake_id)

### Idempotency Test: Re-run Processing

**Scenario**: Run `processNewRawIntake()` multiple times on the same data.

**Expected**:
- No duplicate parents created
- No duplicate students created
- No duplicate subscriptions created (same source_intake_id + student_id)
- Processing status remains "processed"

### Edge Cases

1. **Missing Phone and Email**: Should still create parent with empty phone/email
2. **Multiple Names, No Ages**: Should create one student per name
3. **Multiple Ages, No Names**: Should create placeholder names ("Student 1", "Student 2")
4. **Age Range (6-7)**: Should create one student with age 6 (first number)
5. **Invalid Phone**: Should normalize to null, match by email only
6. **Empty Student Field**: Should create one student with placeholder name

---

## Running Tests

1. Open Google Sheets with the RawIntake data
2. Open Apps Script editor (Extensions → Apps Script)
3. Copy all `.gs` files into the script editor
4. Add test data to RawIntake sheet
5. Run `processNewRawIntake()` function
6. Verify results in Parents, Students, and Subscriptions sheets

## Success Criteria

✅ RawIntake rows are processed once  
✅ Parents are unique (no duplicates by phone/email)  
✅ Students correctly reflect multi-age/multi-name cases  
✅ Subscriptions are accurate and non-duplicated  
✅ Processing is idempotent (safe to re-run)

