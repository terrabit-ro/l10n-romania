## 19.0.0.4.2 (2026-12-17)

- Documentation: the installation steps point to the 19.0 branch.

## 19.0.0.4.1 (2026-12-15)

- The daily update uses the ANAF synchronous service v9: the asynchronous one no longer answers, so no
  partner was updated. At most 100 VAT numbers are sent per request, one request per second.
- A refused request is written in the log, and the VAT numbers unknown to ANAF no longer raise an error.
