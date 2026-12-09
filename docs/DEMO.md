# Demo walkthrough

About five minutes. Every company and invoice is fictional.

## Before recording

```
python tasks.py demo
python tasks.py start
```

Open http://127.0.0.1:8000. Sarvam reads every file, so both commands need the Sarvam key and
credit. **Check the credit balance first**: the demo files carry today's dates, so each new day they
are read and paid for again.

## 1. Purchase orders (1 min)

- **Purchase orders:** approved, cleared, not cleared, reserved, left and expiry for each.
- Open **PO-5602**: money in two states on one PO, the agreed rates, and the rules every invoice
  must meet. Press **Download PDF**.
- Press **Edit**, change a value, give a reason, save. The change appears under *Changes*.

## 2. Upload (1 min)

**Upload invoices**, pick everything in `demo_invoices/`, then **Upload and check**.

| File | What happens | Say |
| --- | --- | --- |
| 1-clean-LSD-2231 | Approved automatically | Nobody had to touch it |
| 2-resend-of-paid-INV-1032 | Held as a duplicate | Same invoice, written `INV 1032` |
| 3-scanned-CF-7781 | Data review | Unsure of the number and date, so it asks |
| 4-wrong-rate-GL-0101 | Exception | Rate differs from the PO |
| 5-unknown-vendor-SH-14 | Exception | Vendor not on file |
| 6-quote-not-an-invoice | Rejected | A quote is not an invoice; Jev agreed before it was rejected |
| 7-does-not-add-up-BR-310 | Exception | Lines do not make the total |
| 8-not-signed-LSD-2240 | Rejected | No signature, stamp or named sign-off on any page |
| 9-tax-on-a-haul-LSD-2245 | Exception | Sales tax on a carrier's haul, which the tax rules expect to be untaxed. Try **Accept the tax as shown**, or set the amount before tax |

The **Tax rules** screen shows the document Gemini reads. As Asha, the AP lead, **Edit the rules**,
for example replace the line starting "None yet" in section 12 with `Lone Star Drayage: tax expected`, give a
reason, and save with the recheck box ticked: file 9 is checked again and approved.

### Optional: by email

With the inbox connected (README), send a PDF to it from another account, then press
**Check now** on the Inbox. It appears as *Emailed by*, and is processed like an upload.
Connect and send one test mail before recording. Use a PDF you have not already uploaded, or it
is rightly held as a duplicate.

## 3. Work the queues (2 min)

- **Data review:** open CF-7781, compare with the page, **Confirm and check again**. It approves.
- **Duplicates:** open the resend of INV-1032. Show both originals, *Highlight differences* and why
  it was flagged. The paid one cannot be removed; remove the new copy.
- **Duplicates:** open the INV-1055 pair and keep the newer one.
- **Exceptions:** open **INV-1041**. It is $600 over PO-5521. Open the PO in a new tab, then approve
  with a reason or reject.

## 4. Records (30 s)

- **Approved:** switch the name at the top right to **Asha** (lead), mark one as paid (password
  `zampcasestudy`), then show it move from *not cleared* to *cleared* on its PO.
- **Rejected:** the reason and a note ready to send to the vendor. Open LSD-2240: **Reopen** has
  *I can see the signature or stamp*, for when a person disagrees with the check.

## If something goes wrong

- A file shows *Could not process*: check the Sarvam key and credit, then **Try again**.
- To start over: stop the server, run `python tasks.py demo`, start it again.
