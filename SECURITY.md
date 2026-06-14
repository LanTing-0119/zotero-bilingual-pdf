# Security Policy

## API Keys

Do not include Doc2X or DeepSeek API keys in issues, pull requests, screenshots,
logs, or test files. The application stores keys in macOS Keychain.

If a key is exposed, revoke it immediately in the provider dashboard and
generate a replacement.

## Reporting

Please report suspected credential leakage or security vulnerabilities
privately to the repository owner through GitHub rather than opening a public
issue containing sensitive details.

## Data Processing

Using this software uploads PDF files to Doc2X and sends extracted text to
DeepSeek. Users are responsible for confirming that this is permitted for the
documents they process.
