# Code Signature / ลายเซ็นโค้ด - discord-ig-note

| | |
|---|---|
| Owner / เจ้าของ | **Nattapat2871** - https://nattapat2871.me |
| Project / โปรเจกต์ | discord-ig-note - discord-ig-note |
| Fingerprint | `NTP2871-DIN-4A4340` |
| License tier | `OPEN` (see [LICENSE](LICENSE)) |
| Created / สร้างเมื่อ | 2026-12-21 23:11:23 +07:00 (Asia/Bangkok) |

## Ownership statement

This project was created by **Nattapat2871**. Every source file carries a signed
header and footer with fingerprint `NTP2871-DIN-4A4340`. The whole tree is listed in
`SIGNATURE.manifest`, signed with Nattapat2871's SSH signing key (`SIGNATURE.sig`)
and timestamped by an RFC 3161 Time-Stamp Authority (`SIGNATURE.tsr`).
Any copy carrying this fingerprint came from this project. Using it outside
the terms in [LICENSE](LICENSE) is copyright infringement.

## คำประกาศความเป็นเจ้าของ

โปรเจกต์นี้สร้างโดย **Nattapat2871** ไฟล์โค้ดทุกไฟล์มี header และ footer ที่ลงลายเซ็นไว้
พร้อม fingerprint `NTP2871-DIN-4A4340` ไฟล์ทั้งหมดในโปรเจกต์ถูกบันทึกไว้ใน
`SIGNATURE.manifest` ซึ่งลงลายมือชื่อด้วย SSH signing key ของ Nattapat2871
(`SIGNATURE.sig`) และประทับเวลาโดยหน่วยงานประทับเวลาตามมาตรฐาน RFC 3161
(`SIGNATURE.tsr`) สำเนาใดที่มี fingerprint นี้ล้วนมาจากโปรเจกต์นี้ การนำไปใช้นอกเหนือ
จากเงื่อนไขใน [LICENSE](LICENSE) ถือเป็นการละเมิดลิขสิทธิ์

## How to verify / วิธีตรวจสอบ

1. Signed commits (ทุก commit ลงลายเซ็น):
   ```
   git log --show-signature -1
   ```
   Expect `Good "git" signature for nattapat2871`. On GitHub, commits show **Verified**.
2. With nam-sign (ตรวจทุกไฟล์ + manifest + timestamp):
   ```
   nam-sign verify --all
   ```
3. Without nam-sign. Save the block below as `allowed_signers`, then run:
   ```
   ssh-keygen -Y verify -f allowed_signers -I nattapat2871 -n nam-sign -s SIGNATURE.sig < SIGNATURE.manifest
   ```
   Then check each file hash: `sha256sum -c SIGNATURE.manifest`
4. Trusted timestamp (FreeTSA, https://freetsa.org/files/cacert.pem and tsa.crt):
   ```
   openssl ts -verify -data SIGNATURE.manifest -in SIGNATURE.tsr -CAfile cacert.pem -untrusted tsa.crt
   ```
5. Per-file footer: `sha256` in the last line equals the sha256 of the file text
   (CRLF to LF) without its two footer lines.

## Public signing keys / allowed_signers

```
nattapat2871 namespaces="nam-sign,git" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICFiEJpxHWQaU4rzhlKXCwwyU+JWNNW3Tc72XQFvzBXR nam-sign@pc
nattapat2871 namespaces="nam-sign,git" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOJZoO1lCE0P2YqVoIJCUnLKWaIVodqLUMroWp2XgstQ nam-sign@vps
```

## Permission / ขออนุญาตใช้งาน

Contact Nattapat2871 via https://nattapat2871.me. ติดต่อขออนุญาตได้ที่ https://nattapat2871.me

Copyright (c) 2026 Nattapat2871. See [LICENSE](LICENSE).
