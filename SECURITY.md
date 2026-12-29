# Security Policy

## Overview

This script has been refactored with security as a top priority. It includes
comprehensive input validation, safe subprocess execution, and error handling to
prevent common vulnerabilities.

## Security Features

### 1. Shell Injection Prevention

**Issue**: Original code used os.system() with string concatenation, allowing
shell injection attacks.

**Solution**: All system calls now use subprocess.run() with argument lists
(no shell=True):

`python
# VULNERABLE (old code)
os.system("docker run -e VAR=" + user_input)

# SAFE (new code)
subprocess.run(["docker", "run", "-e", f"VAR={user_input}"], check=True)
`

This prevents attackers from injecting shell metacharacters like ;, |, &&,
or backticks.

### 2. Input Validation

All user inputs are validated before use:

#### Account Count (oipn)

- Must be a positive integer, unless the validation rules are intentionally
  revised in a reviewed change
- Rejects: negative numbers, zero, non-numeric input, special characters
- Example: "5; rm -rf /" -> REJECTED

#### API ID (piid)

- Must be numeric, unless the validation rules are intentionally revised in a
  reviewed change
- Cannot be empty
- Whitespace is trimmed
- Example: "123; DROP TABLE users" -> REJECTED

#### API Hash (pihash)

- Must be alphanumeric (letters and numbers only), unless the validation rules
  are intentionally revised in a reviewed change
- Cannot be empty
- No spaces, special characters, or shell metacharacters
- Example: "abclight\maule" -> REJECTED

### 3. Error Handling

All subprocess calls use check=True to catch non-zero exit codes and raise
CalledProcessError. Critical errors cause graceful exit with user-friendly
messages:

`python
try:
    subprocess.run(cmd, check=True)
except subprocess.CalledProcessError as e:
    print(f"Build failed (exit code {e.returncode})")
    sys.exit(1)
`

### 4. Secret Protection

- API credentials are never logged or printed in debug output, except in an
  explicitly approved, local-only diagnostic flow
- No credential caching or temporary files
- API credentials are passed to the build as CMake flags on the docker run
  command line. By default the tool does not persist them to disk and enables
  container debug logging; Docker's own runtime variables remain available.
  Only a masked prefix of each credential is logged

## Reporting Security Issues

If you discover a security vulnerability:

1. **Do not** open a public GitHub issue
2. **Do not** post about it on social media
3. Send a detailed report to:
   - **Telegram**: <https://t.me/LightYagami28>
   - Include:
     - Description of the vulnerability
     - Steps to reproduce
     - Potential impact
     - Suggested fix (if any)

We take security seriously and will respond promptly to all security reports.

## More details

See [docs/SECURITY_REFERENCE.md](docs/SECURITY_REFERENCE.md) for testing notes,
known limitations, best practices, version history, and references.
