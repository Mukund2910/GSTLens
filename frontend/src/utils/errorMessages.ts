const ERROR_MAP: Record<string, string> = {
  TASK_UNSUPPORTED_OUT_OF_DOMAIN:
    'GST-IA only handles GST compliance queries. For income tax or TDS questions, please consult your CA directly.',
  TASK_UNSUPPORTED_PERIOD_MISMATCH:
    'The GSTR-2B and purchase register appear to be for different months. Please upload documents for the same period.',
  TASK_UNSUPPORTED_MISSING_FILES:
    'Required files are missing for this analysis type. Please upload all required documents and try again.',
  TASK_UNSUPPORTED_FILE_TOO_LARGE:
    'One or more files exceed the 50MB limit. Please compress or split the file and try again.',
  TASK_UNSUPPORTED_INVALID_FORMAT:
    'One or more files are in an unsupported format. Please check the accepted formats and try again.',
  GSTR2B_SCHEMA_VERSION_UNKNOWN:
    'This GSTR-2B file format is not recognised. Please download a fresh copy from the GST portal and try again.',
  GSTR2B_EMPTY_FILE:
    'The GSTR-2B file is empty — no invoice data was found. Please verify you downloaded the correct file from the GST portal.',
  GSTR2B_PARSE_ERROR:
    'Could not read the GSTR-2B file. The file may be corrupted. Please download a fresh copy and try again.',
  PR_FORMAT_UNKNOWN:
    'Your purchase register format was not recognised. Supported formats: Tally, Zoho, Busy, manual Excel, CSV.',
  PR_EMPTY_FILE:
    'The purchase register file is empty. Please export a register with at least one invoice entry.',
  PR_PARSE_ERROR:
    'Could not read the purchase register file. Please check the file is not password-protected and try again.',
  PR_NO_GSTIN_COLUMN:
    'No GSTIN column was found in your purchase register. Please ensure vendor GSTINs are included.',
  NOTICE_PDF_EMPTY:
    'The notice PDF is empty or could not be read. Please try a different PDF copy of the notice.',
  NOTICE_PDF_PARSE_ERROR:
    'Could not extract text from the notice PDF. Please try uploading a digital (non-scanned) version.',
  NOTICE_OCR_FAILED:
    'Could not read text from this scanned PDF. Please try uploading a digital (non-scanned) version of the notice.',
  NOTICE_TYPE_UNKNOWN:
    'This notice type is not supported. GST-IA handles ASMT-10, DRC-01, DRC-03, DRC-07, REG-03, and ADJ-01.',
  GSTR1_PARSE_ERROR:
    'Could not read the GSTR-1 file. Please download a fresh copy from the GST portal.',
  GSTR3B_PARSE_ERROR:
    'Could not read the GSTR-3B file. Please download a fresh copy from the GST portal.',
  LLM_RATE_LIMIT:
    'AI analysis is temporarily throttled due to high demand. Please try again in a few minutes.',
  ALL_LLMS_EXHAUSTED:
    'AI analysis is temporarily unavailable due to high demand. Your reconciliation data is saved — please try again in a few minutes.',
  LLM_RESPONSE_INVALID:
    'The AI-generated response failed validation. The analysis has been retried automatically. If this persists, please contact support.',
  CONFIDENCE_TOO_LOW:
    'Confidence in this result is below the acceptable threshold. Please review the uploaded files for completeness and try again.',
  GSTIN_VALIDATION_FAILED:
    'One or more GSTINs in your documents failed format validation. Please review the flagged entries.',
  PERIOD_OUT_OF_RANGE:
    'The specified filing period is outside the supported range (April 2017 to present).',
  IDEMPOTENCY_CONFLICT:
    'A job with this idempotency key is already running. Please wait for it to complete.',
  JOB_NOT_FOUND:
    'The requested job could not be found. It may have expired or been deleted.',
  TENANT_NOT_FOUND:
    'Your account could not be verified. Please log out and log back in.',
  RATE_LIMIT_EXCEEDED:
    'You have exceeded your plan\'s request limit. Please upgrade your plan or try again later.',
  INTERNAL_ERROR:
    'An unexpected error occurred on our end. Please try again. If this persists, contact support.',
  STORAGE_ERROR:
    'Could not retrieve the uploaded file. Please re-upload the document and try again.',
}

export function getErrorMessage(code: string): string {
  return ERROR_MAP[code] ?? `An error occurred (${code}). Please try again or contact support.`
}
