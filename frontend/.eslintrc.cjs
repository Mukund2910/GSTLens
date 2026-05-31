module.exports = {
  root: true,
  env: { browser: true, es2020: true },
  extends: [
    'eslint:recommended',
    'plugin:@typescript-eslint/recommended',
    'plugin:react-hooks/recommended',
  ],
  ignorePatterns: ['dist', '.eslintrc.cjs'],
  parser: '@typescript-eslint/parser',
  plugins: ['react-refresh'],
  rules: {
    // React Fast Refresh: components must be the only export from their file.
    // Set to 'error' (not 'warn') so it never counts toward --max-warnings 0.
    'react-refresh/only-export-components': ['error', { allowConstantExport: true }],
    // The codebase uses explicit 'any' and 'unknown' casts in result-parsing code.
    // These are intentional interop patterns, not bugs.
    '@typescript-eslint/no-explicit-any': 'off',
    // Unused vars starting with _ are intentional (e.g. _fileType, _msg).
    '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }],
    // Allow empty catch blocks (used for intentional swallowed errors).
    'no-empty': ['error', { allowEmptyCatch: true }],
  },
}
