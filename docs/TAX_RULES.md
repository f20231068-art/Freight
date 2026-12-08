# Tax rules

These rules say when sales tax should appear on a supplier's invoice. The tax check reads them with
the invoice pages and puts each invoice into one of five cases (section 7). The AP lead can change
them; every change needs a reason and goes into the audit log.

They are company policy, written from public guidance. They are not tax advice and do not cover
every state. Where a state is not listed, the default for the charge applies. Have a tax adviser
review this page before real use. Sources are listed at the end; "secondary" means a guide by a
private firm, not the state itself.

## 1. How the check works

1. Sarvam reads the invoice: lines, subtotal, tax amount, total.
2. Gemini Decision 1 looks at every page (bank details blacked out) with this page and answers:
   which of the five cases applies, and how sure it is.
3. Code acts on the case (section 8), and also runs the checks in section 9 whatever Gemini says.

Gemini chooses a case. It cannot give an amount: every dollar figure comes from Sarvam or from the
analyst.

## 2. What counts as sales tax

**Sales tax** for this check is a tax charged on the sale itself and shown as a separate amount, or
stated as included:

- Sales tax, use tax, state tax, county tax, city or local tax, district tax.
- Hawaii general excise tax (GET) and New Mexico gross receipts tax (GRT) when passed on to us as a
  line on the invoice.
- GST, HST, PST or VAT on a foreign supplier's invoice.

**Not sales tax.** These are charges, checked against the PO like any other line:

- Customs duties, tariffs, anti-dumping duties, the Merchandise Processing Fee (MPF) and Harbor
  Maintenance Fee (HMF) that a customs broker paid for us.
- Fuel excise taxes per gallon: the federal diesel tax (24.3 cents a gallon in the 2020 federal
  compilation) and state motor fuel taxes, including those under IFTA.
- Tolls, permits, scale tickets, port and terminal fees, environmental or disposal fees.
- Heavy Vehicle Use Tax and registration fees.

**No tax** means any of: no tax line; a tax line of $0.00; or the words "tax exempt", "exempt",
"resale", "no tax", "non-taxable" next to the total.

## 3. Which state applies

- **A service done at a place** (storage, repair, terminal handling): the state of that place.
- **Goods delivered** (parts, fuel, supplies): the state they are delivered to.
- **A haul:** the origin and destination states. A haul between two states is interstate.
- **State not shown on the invoice:** use the vendor's address. If neither is known, use the
  default for the charge.

## 4. Settings

Each charge below has an expected setting:

| Setting | Meaning |
| --- | --- |
| **Yes** | Tax should be charged |
| **No** | Tax should not be charged |
| **Either** | Both are acceptable; only the maximum rate applies |

A vendor can override the setting for all its charges, for example when we hold an exemption
certificate for that vendor's state, or after a tax adviser has ruled on that vendor.

## 5. Charges

### 5.1 Carrier haul

Charges from a trucking company, freight carrier or drayage company for moving our freight.

| Charge | What it is | Expected |
| --- | --- | --- |
| Linehaul, base rate, freight, transportation | The base price for moving the freight from origin to destination | No |
| Drayage | A short haul of a container between a port or rail ramp and a nearby warehouse or customer | No |
| Fuel surcharge (FSC) | An extra amount on the haul that follows the price of diesel. It is part of the haul, not a fuel purchase | No |
| Detention | The truck or driver kept waiting at pickup or delivery beyond the free time | No |
| Layover | The driver held overnight because a load was not ready | No |
| Truck ordered not used (TONU) | A truck sent and not loaded | No |
| Stop-off, redelivery, reconsignment | Extra stops, a second delivery attempt, a changed destination | No |
| Liftgate, inside delivery, residential delivery | Extra delivery work by the carrier | No |
| Hazmat | Extra for hazardous goods | No |
| Lumper | Paid to workers who unload the truck at delivery; often a receipt passed on by the carrier | No |
| Chassis, chassis split, per diem | Use of the wheeled frame a container rides on, moving one to the container, or keeping the carrier's container or chassis past free time | No |
| Tolls, scale fees, permits | Passed on at cost | No (not tax, section 2) |

State exceptions:

| State | Rule | Source |
| --- | --- | --- |
| Washington | Hauling for hire pays the public utility tax, a tax on the carrier; no sales tax should be shown | State |
| Hawaii | General excise tax may be passed on as a line | Not checked for freight; set to **Either** |
| New Mexico | Gross receipts tax may be passed on as a line | Not checked for freight; set to **Either** |
| Florida | Transport of property for hire is not taxed | State, via secondary |
| Minnesota, Nebraska | Delivery billed directly by a trucking company is not taxed | State |
| Alabama | A common carrier's separately billed freight is not taxed | State |
| Pennsylvania | Sources disagree; set to **Either** | Secondary |

**Delivery billed by a seller of goods is not a carrier haul.** When a parts or supplies vendor adds
"freight", "delivery" or "shipping" to a bill for goods, it follows the goods (5.5), and some states
tax it: Minnesota, South Dakota and Connecticut tax it; Colorado and Florida do not when it is
separately stated; Alabama taxes it when the seller delivers in its own vehicle.

### 5.2 Customs broker

| Charge | What it is | Expected |
| --- | --- | --- |
| Brokerage fee, entry fee, customs clearance | The broker's own fee for filing the entry | Either |
| ISF filing, bond, documentation fee | Other broker fees | Either |
| Duties, tariffs, MPF, HMF | Paid to US Customs for us and passed on | Not tax (section 2) |

A California ruling says a duty is not taxed when the broker acts as the buyer's agent. Guidance on
the broker's own fee differs by state, so it stays at Either.

### 5.3 Port and terminal

| Charge | What it is | Expected |
| --- | --- | --- |
| Terminal handling, lift on or lift off | Moving the container within the terminal | Either |
| Wharfage | A fee for cargo passing over the wharf | Either |
| Demurrage | A loaded container left in the terminal past its free time | Either |
| Gate fee, terminal storage | Entry to the terminal; storage inside it | Either |

California has included wharfage in the measure of sales tax in some cases. Washington taxes port
work under its business and occupation tax, a tax on the operator.

### 5.4 Warehouse

| Charge | What it is | Expected |
| --- | --- | --- |
| Storage, warehousing | Keeping our goods, usually per pallet or per square foot per month | Either; see states |
| Handling, receiving, put-away, pick and pack, cross-dock | Labour moving our goods in the warehouse | Either |

States for storage, by where the warehouse is:

| Expected | States | Source |
| --- | --- | --- |
| Yes | New York, New Jersey | State |
| Yes | Minnesota | Article, undated |
| Yes, except perishable goods and goods shipped out of state | Mississippi | State (proposed rule) |
| Yes, as a tax on services | Hawaii, New Mexico, South Dakota, West Virginia | Secondary |
| No | South Carolina | State |
| No | Kansas, Maryland, Massachusetts, Michigan | Secondary, 2020 to 2021 |
| Either | Every other state | |

### 5.5 Fleet maintenance

| Charge | What it is | Expected |
| --- | --- | --- |
| Parts, tyres, filters, brakes, oil, fluids | Goods put on our vehicles | Yes |
| Labour, separately stated | The mechanic's time | No; see states |
| Parts and labour as one price | No split between them | Either; see states |
| Shop supplies, environmental or disposal fee | Small fees for consumables and waste | Either |
| Delivery or freight on parts | Follows the parts | See the end of 5.1 |

States:

| State | Rule | Source |
| --- | --- | --- |
| New York, New Jersey, Connecticut | Labour is taxed as well as parts: labour **Yes** | State |
| Iowa | Repair labour is taxed, except labour to install parts not originally part of the vehicle: labour **Either** | State |
| Florida | Labour is taxed when parts are used: labour **Either** | Secondary |
| Texas | One price for parts and labour: the shop pays tax on its parts and charges **No** tax | State |
| Alabama | One price for parts and labour: the whole amount is taxed, **Yes** | State |
| California, Minnesota, Missouri, Texas | Separately stated labour is not taxed: **No** | State |

Some states exempt parts and repairs for trucks used in interstate commerce. Where we hold such an
exemption, set the vendor's override to **No**.

### 5.6 Fuel supplier

| Charge | What it is | Expected |
| --- | --- | --- |
| Clear diesel or gasoline for road use | Fuel that carries road fuel tax | No, except the states below |
| Dyed diesel, off-road fuel | Fuel for equipment off the road, without road fuel tax | Either; see states |
| Diesel exhaust fluid (DEF), oil, other products | Goods | Either |

Most states exempt road fuel from sales tax because fuel tax already applies. States that charge
sales tax or a similar tax on road diesel, per the sources:

| State | Source |
| --- | --- |
| California, Illinois, Michigan, Connecticut, New York, Georgia | Secondary; rates differ between sources |
| Hawaii | General excise tax |

Dyed diesel is taxed in Washington, Missouri, North Carolina, Texas and Florida (secondary).

**Fuel prices often include taxes.** "Price includes all taxes" on a fuel bill usually means the
fuel excise taxes in section 2. For fuel, that statement is **not** case 5: the PO rate per gallon
is compared as billed.

### 5.7 Anything else

| Charge | Expected |
| --- | --- |
| Other goods | Yes |
| Other services | Either |
| Charge that cannot be identified | Either |

## 6. Expected for the whole invoice

- **Expected:** at least one charge is set to Yes.
- **Not expected:** every charge is set to No (charges that are not tax, from section 2, are left out).
- **Either:** anything else.

## 7. The five cases

Checked in this order; the first that fits applies.

| Case | It applies when |
| --- | --- |
| **5. Tax likely included** | No separate tax amount is shown, **and** the page says prices include tax: "tax included", "incl. tax", "inclusive of tax", "all taxes included", "all-inclusive price", "price includes sales tax". Not for fuel (5.6). A round total or a guess is not enough |
| **1. Tax charged, expected** | A tax amount is shown, **or** the page says an amount of tax is included ("includes $80 sales tax"), and the invoice is Expected or Either |
| **2. Tax charged, not expected** | As case 1, and the invoice is Not expected |
| **3. No tax, expected** | No tax (section 2), no statement that tax is included, and the invoice is Expected |
| **4. No tax, not expected** | No tax, and the invoice is Not expected or Either |

## 8. What happens

| Case | Result |
| --- | --- |
| 1 | Passes, if the rate is under the maximum (section 9) |
| 2 | Held: we may be charged tax we do not owe |
| 3 | Held: the tax may be inside the prices unstated, or we may owe use tax to the state |
| 4 | Passes |
| 5 | Held: the analyst enters the amount before tax to compare with the PO |

Passing the tax check does not approve the invoice; every other check still applies.

## 9. Checks code always runs

| Check | Held when |
| --- | --- |
| Maximum rate | Tax is more than **12%** of the amount before tax; **15%** on fuel bills. The highest combined US sales tax rates are around 11.5% (not verified) |
| Readings disagree | Gemini says a tax amount is shown and Sarvam read none, or the other way round |
| Gemini unsure | Its confidence in the case is below 70% |
| Gemini could not answer | Refusal, error or no credit |

## 10. What the analyst can do with a held invoice

- **Set the amount before tax** to compare with the PO. It starts as the total minus Sarvam's tax
  amount, or the total if none was read. A reason is required; the invoice is then checked again.
- **Accept the tax as shown** and continue, with a reason.
- **Reject for tax**, with one of: tax charged that we do not owe; tax missing; wrong tax rate; tax
  included but not stated. A note to the vendor is prepared.

## 11. Changing these rules

Only the AP lead can change them. Each change needs a reason and is written to the audit log. Saving
offers to recheck pending invoices; approved and paid invoices are never rechecked.

## 12. Vendor overrides

One line per vendor, with the reason. These come before every setting above.

None yet. Write each as: vendor name: tax expected, not expected or either, and why.

## Sources

Read through search summaries on 2026-12-08; the pages themselves were not opened.

- Carriers and delivery: [Washington, trucking](https://dor.wa.gov/book/export/html/1005);
  [Washington, motor transportation](https://dor.wa.gov/taxes-rates/other-taxes/public-utility-tax/motor-and-urban-transportation);
  [Minnesota, transportation providers](https://www.revenue.state.mn.us/book/export/html/12916);
  [Minnesota, delivery](https://www.revenue.state.mn.us/sites/default/files/2023-01/FS155.pdf);
  [Nebraska](https://revenue.nebraska.gov/sites/revenue.nebraska.gov/files/doc/info/6-507.pdf);
  [Alabama](https://www.revenue.alabama.gov/faqs/are-freight-charges-taxable/);
  [Louisiana](https://dam.ldr.la.gov/publications/Presentation-Sales-Tax-on-Transportation.pdf);
  [Iowa](https://www.legis.iowa.gov/docs/iac/rule/02-05-2025.701.204.8.pdf);
  [South Dakota](https://dor.sd.gov/media/4ivpeo1d/delivery-charges.pdf);
  [Pennsylvania (secondary)](https://5startruckin.com/trucking-services-taxable-pennsylvania/);
  [shipping by state (secondary)](https://www.avalara.com/us/en/blog/2018/11/how-to-handle-sales-tax-on-shipping-a-state-by-state-guide.html);
  [fuel surcharge (secondary)](https://legalsolutions.blog/when-is-fuel-surcharge-taxable)
- Customs: [California, tariffs](https://cdtfa.ca.gov/lawguides/annotations/235-0060.pdf);
  [Washington, customs brokers](https://dor.wa.gov/forms-publications/publications-subject/tax-topics/customs-brokers)
- Ports: [California, wharfage](https://cdtfa.ca.gov/lawguides/annotations/295-1820.pdf);
  [Washington, stevedoring](https://dor.wa.gov/book/export/html/1101)
- Warehouses: [New York](https://www.tax.ny.gov/pubs_and_bulls/tg_bulletins/st/movers_and_warehousers_storage_services.htm);
  [New Jersey](https://nj.gov/treasury/taxation/pdf/pubs/sales/anj26.pdf);
  [South Carolina](https://dor.sc.gov/resources-site/lawandpolicy/Documents/117-319-Warehousemen.pdf);
  [Mississippi](https://www.sos.ms.gov/adminsearch/ACProposed/00023509b.pdf);
  [Minnesota (article)](https://tcbmag.com/study-mnas-warehouse-tax-unique-among-states/);
  [other states (secondary)](https://www.pods.com/tax-updates)
- Repairs: [Texas](https://comptroller.texas.gov/taxes/publications/94-113.php);
  [Minnesota](https://www.revenue.state.mn.us/guide/service-department-sales);
  [California](https://cdtfa.ca.gov/industry/auto-repair-garages/industry-topics.htm);
  [New York](https://tax.ny.gov/pubs_and_bulls/tg_bulletins/st/auto_repair.htm);
  [New Jersey](https://www.nj.gov/treasury/taxation/pdf/pubs/sales/anj6.pdf);
  [Connecticut](https://www.cga.ct.gov/2007/rpt/2007-R-0107.htm);
  [Missouri](https://dor.mo.gov/taxation/business/documents/Automotive-Repair-Restoration.pdf);
  [Alabama](https://www.revenue.alabama.gov/wp-content/uploads/2021/12/810-6-1-.07.pdf);
  [by state (secondary)](https://repairkarte.com/en/guide/sales-tax-on-repair-services)
- Fuel: [state fuel tax book, 2025](https://taxadmin.org/wp-content/uploads/resources/motor-fuels/motor-fuel-state.book_.pdf);
  [sales tax on fuel by state (secondary)](https://suttax.avior.tax/doc/sut/sales-tax-on-motor-fuel-by-state);
  [federal compilation, 2020](https://www.dla.mil/Portals/104/Documents/Energy/Tax%20and%20Exemption/Tax%20Compilation%202020-09.pdf);
  [California, diesel](https://www.cdtfa.ca.gov/formspubs/l711.pdf)
- Charge names: [Terminal49](https://terminal49.com/glossary/accessorial-service);
  [FreightWaves](https://ratings.freightwaves.com/terms/accessorial-fees);
  [DAT](https://www.dat.com/resources/understanding-freight-accessorial-charges)
