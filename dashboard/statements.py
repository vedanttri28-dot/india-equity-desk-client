"""The three statements of one company, each figure with its source.

filed     income statement, balance sheet and cash flow read straight from the company's own exchange filings (NSE's XBRL files, already on disk
          for the results data). Earliest original filing per period, so a column shows what was said on that day, not a later restatement.
          The filings carry a balance sheet and a cash flow twice a year (March and September) and an income statement every quarter.
long      about ten years from Screener's tables. Restated by Screener, so good for reading and never for past dates.
pages     where the same statements sit in the annual report, as links to the PDF page.
Every filed column is checked: assets against equity and liabilities, the three cash flows against the change in cash, income less expenses
against profit. A gap is shown, never repaired. Descriptive only: nothing else reads this module.
"""
import gzip
import json
import re
import sqlite3
import sys
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")) if p not in sys.path]
import broker_views as BV                                                      # noqa: E402
import company as C                                                            # noqa: E402
import edition                                                                 # noqa: E402
import explore as E                                                            # noqa: E402
import today as T                                                              # noqa: E402

XB, QU, LIB = E.ROOT / "data/raw/nse_results_xbrl", E.ROOT / "data/processed/quarterly_universe", E.ROOT / "data/library.db"
DONE = E.ROOT / "data/statements.db"                                             # only in the clients' copy
TAG = re.compile(r'<[\w-]+:(\w+) [^>]*?contextRef="([^"]+)"[^>]*?>([^<]*)<')
CTX = re.compile(r'<xbrli:context id="(\w+)">(?:(?!</xbrli:context>).)*?<xbrli:startDate>([\d-]+)</xbrli:startDate>\s*<xbrli:endDate>([\d-]+)', re.S)

# tag | label | kind: h heading, t total, s part of the line above, n plain number (not crore), - money going out (printed as a plus in the filing)
PL = """
|Income|h
RevenueFromOperations|Sales
InterestEarned|Interest earned|t
InterestOrDiscountOnAdvancesOrBills|on loans|s
RevenueOnInvestments|on investments|s
InterestOnBalancesWithReserveBankOfIndiaAndOtherInterBankFunds|on balances with the Reserve Bank and banks|s
OtherInterest|other interest|s
InterestIncome|Interest income|s
DividendIncome|Dividend income|s
RentalIncome|Rent|s
FeesAndCommissionIncome|Fees and commission|s
NetGainOnFairValueChanges|Gains on investments held at market value|s
NetGainOnDerecognitionOfFinancialInstrumentsUnderAmortisedCostCategory|Gains on loans sold|s
RevenueFromSaleOfServices|Sale of services|s
OtherRevenueFromOperations|Other operating income|s
GrossPremiumIncome|Premiums, before reinsurance
GrossPremiumsWritten|Premiums written, before reinsurance
NetPremiumIncome|Premiums kept
NetPremiumWritten|Premiums written and kept
PremiumEarned|Premiums earned
IncomeFromInvestmentsNet|Income from investments
OtherIncome|Other income
Income|Total income|t
|Costs|h
CostOfMaterialsConsumed|Materials
PurchasesOfStockInTrade|Goods bought to resell
ChangesInInventoriesOfFinishedGoodsWorkInProgressAndStockInTrade|Change in stock
InterestExpended|Interest paid
EmployeeBenefitExpense|Staff
EmployeesCost|Staff
FeesAndCommissionExpense|Fees and commission paid
ImpairmentOnFinancialInstruments|Loan losses set aside
NetCommission|Commission paid
BenefitsPaidNet|Benefits paid to policyholders
IncurredClaims|Claims
ChangeInActuarialLiability|Added to policy reserves
FinanceCosts|Interest and finance costs
DepreciationDepletionAndAmortisationExpense|Depreciation
OtherExpenses|Other costs
OtherOperatingExpenses|Other operating costs
OperatingExpenses|Operating costs|t
OperatingExpensesRelatedToInsuranceBusiness|Operating costs of the insurance business
Expenses|Total costs|t
ExpenditureExcludingProvisionsAndContingencies|Total costs before provisions|t
|Profit|h
OperatingProfitBeforeProvisionAndContingencies|Operating profit before provisions|t
ProvisionsOtherThanTaxAndContingencies|Provisions, mainly for bad loans
UnderwritingProfitOrLoss|Underwriting result
ProfitBeforeExceptionalItemsAndTax|Profit before one-offs and tax|t
ExceptionalItemsBeforeTax|One-off items
ExceptionalItems|One-off items
ProfitBeforeTax|Profit before tax|t
ProfitLossBeforeTax|Profit before tax|t
ProfitOrLossBeforeTax|Profit before tax|t
ProfitLossFromOrdinaryActivitiesBeforeTax|Profit before tax|t
CurrentTax|Tax for the period|s
DeferredTax|Deferred tax|s
TaxExpense|Tax
ProfitLossForPeriodFromContinuingOperations|Profit from continuing business
ProfitLossFromDiscontinuedOperationsAfterTax|Profit from businesses being closed or sold
ShareOfProfitLossOfAssociatesAndJointVenturesAccountedForUsingEquityMethod|Share of profit of associates and joint ventures
ShareOfProfitLossOfAssociates|Share of profit of associates
ProfitLossForPeriod|Net profit|t
ProfitLossForThePeriod|Net profit before minority share|t
ProfitLossAfterTax|Net profit|t
ProfitLossAfterTaxAndExtraordinaryItems|Net profit|t
ProfitLossOfMinorityInterest|Minority share|s
ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates|Net profit of the group|t
ProfitOrLossAttributableToOwnersOfParent|for this company's shareholders|s
ProfitOrLossAttributableToNonControllingInterests|for minority owners of subsidiaries|s
OtherComprehensiveIncomeNetOfTaxes|Gains and losses booked straight to net worth
ComprehensiveIncomeForThePeriod|Profit including those|t
BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations|Profit a share, ₹|n
DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations|Profit a share if all options convert, ₹|n
BasicEarningsPerShareAfterExtraordinaryItems|Profit a share, ₹|n
DilutedEarningsPerShareAfterExtraordinaryItems|Profit a share if all options convert, ₹|n
BasicAndDilutedEPSAfterExtraordinaryItemsNetOfTaxExpenseForThePeriodNotToBeAnnualized|Profit a share, ₹|n
|Bank health|h
GrossNonPerformingAssets|Bad loans
NonPerformingAssets|Bad loans after provisions
PercentageOfGrossNpa|Bad loans, share of all loans|p
PercentageOfNpa|Bad loans after provisions, share of all loans|p
CET1Ratio|Core capital ratio|p
ReturnOnAssets|Return on assets|p
|Insurer health|h
SolvencyRatio|Solvency ratio, times|n
CombinedRatio|Combined ratio|p
"""
BS_ASSETS = """
PropertyPlantAndEquipment|Plant, property and equipment
CapitalWorkInProgress|Plant still being built
InvestmentProperty|Property held to rent or sell
Goodwill|Goodwill
OtherIntangibleAssets|Other intangibles
IntangibleAssetsUnderDevelopment|Intangibles being developed
BiologicalAssetsOtherThanBearerPlants|Living assets
InvestmentsAccountedForUsingEquityMethod|Stakes in associates and joint ventures
NoncurrentInvestments|Long-term investments
TradeReceivablesNoncurrent|Customers owe, long term
LoansNoncurrent|Loans given, long term
OtherNoncurrentFinancialAssets|Other long-term financial assets
DeferredTaxAssetsNet|Deferred tax assets
OtherNoncurrentAssets|Other long-term assets
NoncurrentAssets|Long-term assets|t
Inventories|Stock
CurrentInvestments|Short-term investments
TradeReceivablesCurrent|Customers owe
CashAndCashEquivalents|Cash
BankBalanceOtherThanCashAndCashEquivalents|Other bank balances
LoansCurrent|Loans given
OtherCurrentFinancialAssets|Other financial assets
CurrentTaxAssets|Tax paid ahead
OtherCurrentAssets|Other short-term assets
CurrentAssets|Short-term assets|t
NoncurrentAssetsClassifiedAsHeldForSale|Assets held for sale
RegulatoryDeferralAccountDebitBalancesAndRelatedDeferredTaxAssets|Regulatory balances owed to the company
"""
BS_LENDER = """
CashAndCashEquivalents|Cash
BankBalanceOtherThanCashAndCashEquivalents|Other bank balances
DerivativeFinancialInstrumentsFinancialAssets|Currency and commodity contracts in profit
TradeReceivables|Customers owe
OtherReceivables|Other amounts owed
Loans|Loans given
Investments|Investments
OtherFinancialAssets|Other financial assets
FinanicalAssets|Financial assets|t
CurrentTaxAssetsNet|Tax paid ahead
DeferredTaxAssetsNet|Deferred tax assets
InvestmentProperty|Property held to rent or sell
PropertyPlantAndEquipment|Plant, property and equipment
CapitalWorkInProgress|Offices still being built
IntangibleAssetsUnderDevelopment|Intangibles being developed
Goodwill|Goodwill
OtherIntangibleAssets|Other intangibles
OtherNonFinancialAssets|Other assets
NonFinancialAssets|Other than financial assets|t
"""
BS_BANK = """
CashAndBalancesWithReserveBankOfIndia|Cash and balances with the Reserve Bank
BalancesWithBanksAndMoneyAtCallAndShortNotice|Balances with other banks
Investments|Investments
Advances|Loans given
FixedAssets|Fixed assets
OtherAssets|Other assets
"""
EQ = """
EquityShareCapital|Share capital
Capital|Share capital
OtherEquity|Reserves
ReservesAndSurplus|Reserves
EquityAttributableToOwnersOfParent|Shareholders' money|t
NonControllingInterest|Minority owners of subsidiaries
MinorityInterest|Minority owners of subsidiaries
Equity|Net worth|t
"""
BS_GEN = "\n|What it owns|h" + BS_ASSETS + "Assets|Total assets|t\n|Who paid for it: owners|h" + EQ + """|Who paid for it: lenders and suppliers|h
BorrowingsNoncurrent|Long-term borrowings
TradePayablesNoncurrent|Owed to suppliers, long term
OtherNoncurrentFinancialLiabilities|Leases and other long-term dues
ProvisionsNoncurrent|Provisions, long term
DeferredTaxLiabilitiesNet|Deferred tax
DeferredGovernmentGrantsNoncurrent|Government grants, long term
OtherNoncurrentLiabilities|Other long-term liabilities
NoncurrentLiabilities|Long-term liabilities|t
BorrowingsCurrent|Short-term borrowings
TradePayablesCurrent|Owed to suppliers
TotalOutstandingDuesOfMicroEnterpriseAndSmallEnterpriseCurrent|of which small suppliers|s
OtherCurrentFinancialLiabilities|Leases and other short-term dues
OtherCurrentLiabilities|Other short-term liabilities
ProvisionsCurrent|Provisions
CurrentTaxLiabilities|Tax due
DeferredGovernmentGrantsCurrent|Government grants
CurrentLiabilities|Short-term liabilities|t
LiabilitiesDirectlyAssociatedWithAssetsInDisposalGroupClassifiedAsHeldForSale|Owed by businesses being sold
Liabilities|Total liabilities|t
EquityAndLiabilities|Total equity and liabilities|t
"""
BS_LEN = "\n|What it owns|h" + BS_LENDER + "Assets|Total assets|t\n|Who paid for it: owners|h" + EQ + """|Who paid for it: lenders and depositors|h
DerivativeFinancialInstrumentsFinancialLiabilities|Currency and commodity contracts in loss
TotalOutstandingDuesOfMicroEnterpriseAndSmallEnterprise|Owed to small suppliers
TotalOutstandingDuesOfCreditorsOtherThanMicroEnterpriseAndSmallEnterprise|Owed to other suppliers
TotalOutstandingDuesOfMicroEnterpriseAndSmallEnterpriseOtherPayables|Other dues to small suppliers
TotalOutstandingDuesOfCreditorsOtherThanMicroEnterpriseAndSmallEnterpriseOtherPayables|Other dues
DebtSecurities|Bonds issued
Borrowings|Borrowings
Deposits|Deposits
SubordinatedLiabilities|Subordinated debt
OtherFinancialLiabilities|Other financial dues
FinancialLiabilities|Financial liabilities|t
CurrentTaxLiabilities|Tax due
Provisions|Provisions
DeferredTaxLiabilitiesNet|Deferred tax
OtherNonFinancialLiabilities|Other liabilities
NonFinancialLiabilities|Other than financial liabilities|t
EquityAndLiabilities|Total equity and liabilities|t
"""
BS_BNK = "\n|What it owns|h" + BS_BANK + "Assets|Total assets|t\n|Who paid for it|h" + EQ + """Deposits|Deposits
Borrowings|Borrowings
OtherLiabilitiesAndProvisions|Other liabilities and provisions
CapitalAndLiabilities|Total capital and liabilities|t
"""
BS_INS = """
|Where the money came from|h
ShareCapital|Share capital
ReservesAndSurplus|Reserves
ShareholdersFunds|Shareholders' money|t
Borrowings|Borrowings
PolicyLiabilities|Owed to policyholders
InsuranceReserve|Insurance reserves
ProvisionForLinkedLiabilities|Owed on market-linked policies
PolicyholdersFunds|Policyholders' money|t
FundsForFutureAppropriations|Not yet shared out
SourcesOfFunds|Total|t
|Where it is|h
InvestmentsShareholders|Shareholders' investments
InvestmentsPolicyholders|Policyholders' investments
AssetsHeldToCoverLinkLiabilities|Held for market-linked policies
Loans|Loans given
FixedAssets|Fixed assets
DeferredTaxAsset|Deferred tax asset
NetCurrentAssets|Short-term assets less dues
ApplicationOfFunds|Total|t
"""
CF = """
|Cash from the business|h
ProfitBeforeTax|Profit before tax
AdjustmentsForDepreciationAndAmortisationExpense|Depreciation added back
AdjustmentsForFinanceCosts|Interest cost added back
AdjustmentsForInterestIncome|Interest income taken out|-
AdjustmentsForDividendIncome|Dividend income taken out|-
AdjustmentsForDecreaseIncreaseInInventories|Change in stock
AdjustmentsForDecreaseIncreaseInTradeReceivablesCurrent|Change in what customers owe
AdjustmentsForDecreaseIncreaseInTradeReceivablesNoncurrent|Change in what customers owe, long term
AdjustmentsForDecreaseIncreaseInTradeReceivables|Change in what customers owe
AdjustmentsForIncreaseDecreaseInTradePayablesCurrent|Change in what is owed to suppliers
AdjustmentsForIncreaseDecreaseInTradePayablesNoncurrent|Change in what is owed to suppliers, long term
AdjustmentsForIncreaseDecreaseInTradePayables|Change in what is owed to suppliers
AdjustmentsForDecreaseIncreaseInOtherCurrentAssets|Change in other short-term assets
AdjustmentsForDecreaseIncreaseInOtherNoncurrentAssets|Change in other long-term assets
AdjustmentsForOtherFinancialAssetsCurrent|Change in other financial assets
AdjustmentsForOtherFinancialAssetsNoncurrent|Change in other long-term financial assets
AdjustmentsForOtherBankBalances|Change in other bank balances
AdjustmentsForIncreaseDecreaseInOtherCurrentLiabilities|Change in other short-term dues
AdjustmentsForIncreaseDecreaseInOtherNoncurrentLiabilities|Change in other long-term dues
AdjustmentsForOtherFinancialLiabilitiesCurrent|Change in other financial dues
AdjustmentsForOtherFinancialLiabilitiesNoncurrent|Change in other long-term financial dues
AdjustmentsForProvisions|Provisions
AdjustmentsForProvisionsCurrent|Provisions
AdjustmentsForProvisionsNoncurrent|Provisions, long term
AdjustmentsForWorkingCapital|Change in working capital
AdjustmentsForImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss|Losses in value added back
AdjustmentsForUnrealisedForeignExchangeLossesGains|Currency losses not yet paid
AdjustmentsForSharebasedPayments|Staff share plans
AdjustmentsForFairValueGainsLosses|Gains on investments not yet sold
AdjustmentsForUndistributedProfitsOfAssociates|Associates' profit not received
OtherAdjustmentsForWhichCashEffectsAreInvestingOrFinancingCashFlow|Items counted under investing or financing
OtherAdjustmentsToReconcileProfitLoss|Other adjustments
OtherAdjustmentsForNoncashItems|Other items without cash
ShareOfProfitAndLossFromPartnershipFirmOrAssociationOfPersonsOrLimitedLiabilityPartnerships|Share of partnership profit
AdjustmentsForReconcileProfitLoss|All adjustments|t
CashFlowsFromUsedInOperations|Cash before tax|t
IncomeTaxesPaidRefundClassifiedAsOperatingActivities|Tax paid|-
InterestPaidClassifiedAsOperatingActivities|Interest paid|-
InterestReceivedClassifiedAsOperatingActivities|Interest received
DividendsReceivedClassifiedAsOperatingActivities|Dividends received
OtherInflowsOutflowsOfCashClassifiedAsOperatingActivities|Other
CashFlowsFromUsedInOperatingActivities|Cash from the business|t
|Invested|h
PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities|Spent on plant and equipment|-
PurchaseOfTangibleAssetsClassifiedAsInvestingActivities|Spent on plant and equipment|-
ProceedsFromSalesOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities|Plant and equipment sold
ProceedsFromSalesOfTangibleAssetsClassifiedAsInvestingActivities|Plant and equipment sold
PurchaseOfInvestmentPropertyClassifiedAsInvestingActivities|Property bought|-
ProceedsFromSalesOfInvestmentPropertyClassifiedAsInvestingActivities|Property sold
PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities|Intangibles bought|-
PurchaseOfIntangibleAssetsUnderDevelopment|Intangibles developed|-
ProceedsFromSalesOfIntangibleAssetsClassifiedAsInvestingActivities|Intangibles sold
CashFlowsUsedInObtainingControlOfSubsidiariesOrOtherBusinessesClassifiedAsInvestingActivities|Companies bought|-
CashFlowsFromLosingControlOfSubsidiariesOrOtherBusinessesClassifiedAsInvestingActivities|Companies sold
OtherCashPaymentsToAcquireEquityOrDebtInstrumentsOfOtherEntitiesClassifiedAsInvestingActivities|Investments bought|-
OtherCashReceiptsFromSalesOfEquityOrDebtInstrumentsOfOtherEntitiesClassifiedAsInvestingActivities|Investments sold
OtherCashPaymentsToAcquireInterestsInJointVenturesClassifiedAsInvestingActivities|Put into joint ventures|-
OtherCashReceiptsFromSalesOfInterestsInJointVenturesClassifiedAsInvestingActivities|Joint venture stakes sold
PurchaseOfOtherLongTermAssetsClassifiedAsInvestingActivities|Other long-term assets bought|-
ProceedsFromSalesOfOtherLongTermAssetsClassifiedAsInvestingActivities|Other long-term assets sold
CashAdvancesAndLoansMadeToOtherPartiesClassifiedAsInvestingActivities|Loans given|-
CashReceiptsFromRepaymentOfAdvancesAndLoansMadeToOtherPartiesClassifiedAsInvestingActivities|Loans repaid to the company
CashPaymentsForFutureContractsForwardContractsOptionContractsAndSwapContractsClassifiedAsInvestingActivities|Paid on currency and commodity contracts|-
CashReceiptsFromFutureContractsForwardContractsOptionContractsAndSwapContractsClassifiedAsInvestingActivities|Received on currency and commodity contracts
DividendsReceivedClassifiedAsInvestingActivities|Dividends received
InterestReceivedClassifiedAsInvestingActivities|Interest received
IncomeTaxesPaidRefundClassifiedAsInvestingActivities|Tax paid|-
ProceedsFromGovernmentGrantsClassifiedAsInvestingActivities|Government grants
OtherInflowsOutflowsOfCashClassifiedAsInvestingActivities|Other, including deposits and funds
CashFlowsFromUsedInInvestingActivities|Cash used for investing|t
|Raised and paid back|h
ProceedsFromIssuingSharesClassifiedAsFinancingActivities|New shares sold
ProceedsFromIssuingShares|New shares sold
ProceedsFromIssuingOtherEquityInstruments|Other equity raised
ProceedsFromExerciseOfStockOptions|Staff options taken up
PaymentsToAcquireOrRedeemEntitysShares|Own shares bought back|-
PaymentsOfOtherEquityInstruments|Other equity paid back|-
ProceedsFromChangesInOwnershipInterestsInSubsidiaries|Part of a subsidiary sold
PaymentsFromChangesInOwnershipInterestsInSubsidiaries|More of a subsidiary bought|-
ProceedsFromIssuingDebenturesNotesBondsEtc|Bonds issued
ProceedsFromBorrowingsClassifiedAsFinancingActivities|Borrowed
RepaymentsOfBorrowingsClassifiedAsFinancingActivities|Borrowings repaid|-
PaymentsOfFinanceLeaseLiabilitiesClassifiedAsFinancingActivities|Leases paid|-
PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities|Leases paid|-
DividendsPaidClassifiedAsFinancingActivities|Dividends paid|-
InterestPaidClassifiedAsFinancingActivities|Interest paid|-
IncomeTaxesPaidRefundClassifiedAsFinancingActivities|Tax paid|-
OtherInflowsOutflowsOfCashClassifiedAsFinancingActivities|Other
CashFlowsFromUsedInFinancingActivities|Cash raised, less paid back|t
|In all|h
IncreaseDecreaseInCashAndCashEquivalentsBeforeEffectOfExchangeRateChanges|Change in cash before currency moves
EffectOfExchangeRateChangesOnCashAndCashEquivalents|Currency moves
IncreaseDecreaseInCashAndCashEquivalents|Change in cash|t
CashAndCashEquivalentsCashFlowStatement|Cash at the end|t
"""
SECTIONS = [("CashFlowsFromUsedInInvestingActivities", "Invested"), ("CashFlowsFromUsedInFinancingActivities", "Raised and paid back")]


def parse(text):
    return [tuple((l.split("|") + ["", ""])[:3]) for l in text.strip().splitlines()]


SPEC = {k: parse(v) for k, v in {"pl": PL, "gen": BS_GEN, "lender": BS_LEN, "bank": BS_BNK, "insurer": BS_INS, "cf": CF}.items()}


def part(head):
    """The lines of one cash flow section."""
    on, out = False, []
    for t, l, k in SPEC["cf"]:
        if k == "h":
            on = l == head
        elif on and k != "t":
            out.append((t, k))
    return out


def num(v):
    try:
        return float(v)
    except ValueError:
        return None


def read(text):
    """One filing -> {'q': income statement of the quarter, 'y': income statement and cash flow of the year so far, 'i': balance sheet}, kind, months, basis."""
    ctx = {c: (a, b) for c, a, b in CTX.findall(text)}
    D = {"OneD": {}, "FourD": {}, "OneI": {}}
    for t, c, v in TAG.findall(text):
        if c in D and t not in D[c]:
            D[c][t] = v
    i = D["OneI"]
    kind = "insurer" if "SourcesOfFunds" in i or "PolicyholdersFunds" in i else "bank" if "Advances" in i or "InterestExpended" in D["OneD"] else "lender" if "NonFinancialAssets" in i or "FeesAndCommissionIncome" in D["OneD"] else "gen"
    a = D["FourD"].get("DateOfStartOfReportingPeriod") or ctx.get("FourD", ("", ""))[0]
    b = D["FourD"].get("DateOfEndOfReportingPeriod") or ctx.get("FourD", ("", ""))[1]
    if not a and b[5:7] in ("03", "09"):                       # some 2023 forms leave the start out; the column is the year so far by the form's own definition
        a = f"{int(b[:4]) - (b[5:7] == '03')}-04-01"
    try:
        months = round((date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days / 30.4)
    except ValueError:
        months = None
    basis = (D["OneD"].get("NatureOfReportStandaloneConsolidated") or D["FourD"].get("NatureOfReportStandaloneConsolidated") or "").lower()
    return {**{k: {t: num(v) for t, v in D[c].items() if num(v) is not None} for k, c in (("q", "OneD"), ("y", "FourD"), ("i", "OneI"))}, "kind": kind, "months": months, "basis": basis}


def signed(y):
    """Cash flow lines with money going out as a minus. Filers print payments either as plain figures or already negative, so the section total decides
    which one this filing did. Returns the lines and the gap left in each section."""
    out, gaps = dict(y), {}
    for t, _, k in SPEC["cf"]:
        if k == "-" and t in out and t not in {x for _, h in SECTIONS for x, _ in part(h)}:
            out[t] = -abs(out[t]) if t.startswith("Income") or t.startswith("InterestPaid") else -out[t]
    for total, head in SECTIONS:
        L, want = part(head), y.get(total)
        if want is None:
            continue
        ways = [{t: (-y[t] if k == "-" else y[t]) for t, k in L if t in y}, {t: y[t] for t, k in L if t in y}, {t: (-abs(y[t]) if k == "-" else y[t]) for t, k in L if t in y}]
        best = min(ways, key=lambda w: abs(sum(w.values()) - want))
        out.update(best)
        gaps[head] = sum(best.values()) - want
    return out, gaps


def checks(f):
    """[(what, gap in crore, size it is measured against)] for one parsed filing."""
    i, y, out = f["i"], f["y"], []
    right = i.get("EquityAndLiabilities") or i.get("CapitalAndLiabilities")
    if i.get("Assets") and right:
        out.append(("Balance sheet", (i["Assets"] - right) / 1e7, i["Assets"] / 1e7))
    elif i.get("SourcesOfFunds") and i.get("ApplicationOfFunds"):
        out.append(("Balance sheet", (i["SourcesOfFunds"] - i["ApplicationOfFunds"]) / 1e7, i["SourcesOfFunds"] / 1e7))
    c = [y.get(f"CashFlowsFromUsedIn{k}Activities") for k in ("Operating", "Investing", "Financing")]
    net, fx = y.get("IncreaseDecreaseInCashAndCashEquivalents"), y.get("EffectOfExchangeRateChangesOnCashAndCashEquivalents") or 0
    if None not in c and net is not None:
        out.append(("Cash flow", (sum(c) + fx - net) / 1e7, max(map(abs, c)) / 1e7))
    if y.get("Income") and y.get("Expenses") and y.get("ProfitBeforeExceptionalItemsAndTax") is not None:
        out.append(("Income statement", (y["Income"] - y["Expenses"] - y["ProfitBeforeExceptionalItemsAndTax"]) / 1e7, y["Income"] / 1e7))
    return out


def done(table, col, k):
    """The clients' copy holds no raw filings: client_copy.py read them where they are and stored the result."""
    c = sqlite3.connect(f"file:{DONE.as_posix()}?mode=ro", uri=True)
    try:
        r = c.execute(f"SELECT body FROM {table} WHERE {col} = ?", (k,)).fetchone()
    finally:
        c.close()
    return json.loads(gzip.decompress(r[0])) if r else None


@lru_cache(maxsize=64)
def filings(sym, stamp):
    """Every usable filing of one company, oldest first: the earliest original of each quarter, consolidated where the company files it."""
    if DONE.exists():
        return done("filings", "symbol", sym) or []
    import fetch_quarterly as FQ
    p = QU / f"{sym}.json"
    rows = json.loads(p.read_text(encoding="utf-8"))["rows"] if p.exists() else []
    if not rows:                                              # the six hotel names are kept in their own file
        h = sorted(QU.parent.glob("quarterly_results_*.json"))
        rows = [r for r in json.loads(h[-1].read_text(encoding="utf-8"))["rows"] if r["symbol"] == sym] if h else []
    out = []
    for r in rows:
        base = r.get("basis") or "consolidated"               # rows written before 2026-12-16 carry no basis; that fetch took group accounts only
        if FQ.scale_outlier(r, rows):
            continue                                          # the filer's own unit error: refused everywhere, never rescaled
        L = sorted((XB / sym).glob(f"{r['quarter_end']}_*.xml"), key=lambda f: int(re.sub(r"\D", "", f.stem.split("_")[1]) or 0))
        got = [read(f.read_text(encoding="utf-8", errors="replace")) for f in L]
        f = next((g for g in got if g["basis"].startswith(base[:5])), got[0] if len(got) == 1 else None)
        if f:
            out.append({**f, "end": r["quarter_end"], "at": r["filed_at_ist"], "url": r["xbrl"], "basis": base})
    return sorted(out, key=lambda f: f["end"])


def table(spec, cols, pick):
    """[{name, v, k}] for the lines any column prints with something other than zero; headings stay only when a line follows them."""
    rows, head = [], None
    for t, label, k in SPEC[spec]:
        if k == "h":
            head = {"name": label, "k": "h", "v": []}
            continue
        v = [pick(c).get(t) for c in cols]
        if not any(v):
            continue
        d = 1 if k in ("n", "p") else 1e7
        v = [None if x is None else round(100 * x if k == "p" and abs(x) < 1 else x / d, 2) for x in v]
        same = next((r for r in rows if r["name"] == label and r["k"] == (k if k in ("t", "s", "n", "p") else "") and all(a is None or b is None or a == b for a, b in zip(r["v"], v))), None)
        if same:                                              # the older and the newer form use two tags for one line
            same["v"] = [a if a is not None else b for a, b in zip(same["v"], v)]
            continue
        if head:
            rows.append(head)
            head = None
        rows.append({"name": label, "v": v, "k": k if k in ("t", "s", "n", "p") else ""})
    return rows


def column(f, what):
    m = "JanFebMarAprMayJunJulAugSepOctNovDec"[3 * int(f["end"][5:7]) - 3:][:3]
    return {"name": f"{m} {f['end'][:4]}", "sub": what, "on": T.day(f["at"][:10]), "url": f["url"]}


def yearly(f):
    return f["months"] is not None and 11 <= f["months"] <= 18 and bool(f["y"])


def filed(sym, stamp):
    F = filings(sym, stamp)
    if not F:
        return None
    kind = F[-1]["kind"] if F[-1]["i"] else next((f["kind"] for f in reversed(F) if f["i"]), F[-1]["kind"])
    top = lambda d: d.get("RevenueFromOperations") or d.get("InterestEarned") or d.get("Income") or 0
    Y = [f for f in F if yearly(f) and not (f["q"] and top(f["y"]) and top(f["y"]) < 1.3 * top(f["q"]) and f["months"] >= 11)]      # a 'year' that equals its last quarter is a mislabelled column
    H = [f for f in F if f["i"]]
    HC = [f for f in F if f["y"].get("CashFlowsFromUsedInOperatingActivities") is not None]
    S = {id(f): signed(f["y"]) for f in HC}
    word = lambda f: f"{f['months']} months" if f["months"] else ""
    Q = [f for f in F if f["q"]][-9:]
    Yb, Yc = [f for f in Y if f["i"]], [f for f in Y if id(f) in S]
    out = {"kind": kind,
           "pl": {"y": {"cols": [column(f, word(f)) for f in Y], "rows": table("pl", Y, lambda f: f["y"])}, "q": {"cols": [column(f, "3 months") for f in Q], "rows": table("pl", Q, lambda f: f["q"])}},
           "bs": {"y": {"cols": [column(f, "year end") for f in Yb], "rows": table(kind, Yb, lambda f: f["i"])}, "q": {"cols": [column(f, "on the day") for f in H[-8:]], "rows": table(kind, H[-8:], lambda f: f["i"])}},
           "cf": {"y": {"cols": [column(f, word(f)) for f in Yc], "rows": table("cf", Yc, lambda f: S[id(f)][0])}, "q": {"cols": [column(f, word(f)) for f in HC[-8:]], "rows": table("cf", HC[-8:], lambda f: S[id(f)][0])}}}
    bad, good = [], 0
    for f in F:
        for what, gap, size in checks(f):
            if abs(gap) > max(1, .002 * abs(size)):
                bad.append(f"{what}, {column(f, '')['name']}: off by ₹{abs(gap):,.0f} crore")
            else:
                good += 1
    for f in HC:
        for head, gap in S[id(f)][1].items():
            if abs(gap) / 1e7 > max(1, .01 * max(abs(f["y"].get(t) or 0) for t, _ in SECTIONS) / 1e7):
                bad.append(f"Cash flow, {column(f, '')['name']}, '{head}': the lines add to ₹{abs(gap) / 1e7:,.0f} crore more or less than the printed total")
            else:
                good += 1
    return {**out, "good": good, "bad": bad[::-1][:12], "nbad": len(bad), "basis": F[-1]["basis"], "say": story(kind, Yb or H, S)}


def story(kind, L, S):
    """What the newest year end says, in three lines."""
    if not L:
        return []
    f, say = L[-1], []
    i, y, cr = f["i"], S.get(id(f), (f["y"],))[0], lambda v: f"₹{abs(v) / 1e7:,.0f} crore"
    at, g = column(f, "")["name"], lambda *k: sum(i.get(x) or 0 for x in k)
    if kind == "gen" and i.get("Assets"):
        A = i["Assets"]
        own, debt, sup = i.get("Equity") or 0, g("BorrowingsNoncurrent", "BorrowingsCurrent"), g("TradePayablesCurrent", "TradePayablesNoncurrent")
        say.append(f"In {at} it ran {cr(A)} of assets. Owners paid for {100 * own / A:.0f}% of that, lenders for {100 * debt / A:.0f}% and suppliers for {100 * sup / A:.0f}%.")
        cash = g("CashAndCashEquivalents", "BankBalanceOtherThanCashAndCashEquivalents", "CurrentInvestments")
        say.append(f"Cash and short-term investments of {cr(cash)} are {'more' if cash >= debt else 'less'} than its borrowings of {cr(debt)}." if debt else f"It has no borrowings and {cr(cash)} in cash and short-term investments.")
    elif kind == "bank" and i.get("Assets"):
        say.append(f"In {at} it had {cr(i.get('Advances') or 0)} of loans given against {cr(i.get('Deposits') or 0)} of deposits, so {100 * (i.get('Advances') or 0) / (i.get('Deposits') or 1):.0f}% of deposits are lent out.")
    elif kind == "lender" and i.get("Assets") and i.get("Equity"):
        say.append(f"In {at} every ₹1 of owners' money carried ₹{i['Assets'] / i['Equity']:.1f} of assets, {cr(i['Assets'])} in all.")
    o = y.get("CashFlowsFromUsedInOperatingActivities")
    if o is not None and kind == "gen":
        cap = -(y.get("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities") or y.get("PurchaseOfTangibleAssetsClassifiedAsInvestingActivities") or 0)
        div = -(y.get("DividendsPaidClassifiedAsFinancingActivities") or 0)
        say.append(f"Over the {f['months']} months the business {'brought in' if o >= 0 else 'used up'} {cr(o)} of cash" + (f", spent {cr(cap)} on plant and equipment" if cap > 0 else "") + (f" and paid {cr(div)} in dividends" if div > 0 else "") + ".")
    return say


LONG = {"pl": [("Sales", "Sales", ""), ("Revenue", "Revenue", ""), ("Expenses", "Costs", ""), ("Operating Profit", "Operating profit", "t"), ("Financing Profit", "Profit before provisions", "t"), ("Other Income", "Other income", ""), ("Interest", "Interest", ""), ("Depreciation", "Depreciation", ""), ("Profit before tax", "Profit before tax", "t"), ("Tax %", "Tax, % of profit", "p"), ("Net Profit", "Net profit", "t"), ("EPS in Rs", "Profit a share, ₹", "n"), ("Dividend Payout %", "Paid out as dividends, %", "p")],
        "bs": [("Fixed Assets", "Plant, property and intangibles", ""), ("CWIP", "Plant still being built", ""), ("Investments", "Investments", ""), ("Other Assets", "Stock, customers, cash and other", ""), ("Total Assets", "Total assets", "t"), ("Equity Capital", "Share capital", ""), ("Reserves", "Reserves", ""), ("Deposits", "Deposits", ""), ("Borrowings", "Borrowings", ""), ("Borrowing", "Borrowings", ""), ("Other Liabilities", "Suppliers and other dues", ""), ("Total Liabilities", "Total equity and liabilities", "t")],
        "cf": [("Cash from Operating Activity", "Cash from the business", ""), ("Cash from Investing Activity", "Cash used for investing", ""), ("Cash from Financing Activity", "Cash raised, less paid back", ""), ("Net Cash Flow", "Change in cash", "t"), ("Free Cash Flow", "Left after plant and equipment", "t")]}
STMT = {"pl": "profit-loss", "bs": "balance-sheet", "cf": "cash-flow"}


def long_run(con, isin):
    P, O, on, basis = C.pages(con, isin)
    out = {}
    for k, lines in LONG.items():
        s = STMT[k]
        cols = [p for p in O.get(s, []) if p != "TTM"][-12:]
        out[k] = {"cols": [{"name": " ".join(p.split()[:2]), "sub": C.heading(p).partition(", ")[2] or "", "on": "", "url": ""} for p in cols],
                  "rows": [{"name": n, "k": t, "v": [P[s][l].get(p) for p in cols]} for l, n, t in lines if l in P[s] and any(P[s][l].get(p) for p in cols)]}
    u = T.one(con, "SELECT source_url FROM vendor_fundamentals_snapshot WHERE isin = ? AND snapshot_date = ? LIMIT 1", isin, on) if on else None
    return {**out, "on": T.day(on) if on else "", "basis": "group accounts" if basis == "consolidated" else "the company alone", "url": u or ""}


FIND = [("Balance sheet", r"balance sheet", ("total assets", "liabilities", "equity")), ("Income statement", r"profit (?:and|&) loss|income statement|revenue account", ("total income", "expenses", "tax", "per")), ("Cash flow", r"cash flows?", ("operating activities", "profit before", "depreciation"))]


def report_pages(isin):
    """The pages of the newest annual report on file that print each statement: group accounts first, else the company alone."""
    if not LIB.exists():
        return None
    lib = sqlite3.connect(f"file:{LIB.as_posix()}?mode=ro", uri=True)
    try:
        d = lib.execute("SELECT doc_id, url, period, announced_at, pages FROM doc WHERE isin = ? AND kind LIKE 'annual%' ORDER BY announced_at DESC LIMIT 1", (isin,)).fetchone()
        if not d:
            return None
        out = []
        P = [(int(n), re.sub(r"\s+", " ", t)) for n, t in lib.execute("SELECT page_no, text FROM page WHERE page MATCH ? AND doc_id = ?", ('("total assets" OR "operating activities" OR "total expenses" OR "total income")', d[0]))]
        for name, title, need in FIND:
            best = None
            for n, t in P:
                low = t.lower()
                m = re.search(title, low[:900])
                figs = len(re.findall(r"\d[\d,]*\.?\d*", t))
                if not m or figs < 40 or not all(x in low for x in need):
                    continue
                s = (3 if "consolidated" in low[:900] else 0) + (2 if m.start() < 260 else 0) + (1 if re.search(r"as (?:at|per)|for the year ended", low[:1200]) else 0) - (2 if len(t) > 6500 else 0) - (3 if re.search(r"notes? (?:to|forming)|ratio|five.year|ten.year|highlights|segment", low[:500]) and "accompanying" not in low else 0)
                if s >= 2 and (best is None or s > best[0]):
                    best = (s, n, "consolidated" in low[:900])
            if best:
                out.append({"name": name, "page": best[1], "url": f"{d[1]}#page={best[1]}", "alone": not best[2]})
        return {"rows": out, "year": d[2] or "", "on": T.day(d[3][:10]) if d[3] else "", "url": d[1]} if d[1] else None
    finally:
        lib.close()


def ahead(con, isin, sym, f):
    """What brokers assume comes next, beside what the company filed. Yahoo's averages from our own dated copy: assumed figures, labelled so everywhere."""
    days = sorted(p.name for p in C.EST.glob("20??-??-??") if (p / f"{sym}.json").exists())
    v = con.execute("SELECT price, mcap_cr, pe, implied_g_12, fcf_base FROM valuation_snapshot WHERE isin = ?", (isin,)).fetchone()
    own = None
    if v and v[3] is not None:
        own = {"g": round(100 * v[3]), "price": v[0], "base": round(v[4]) if v[4] else None}
    if not days:
        return {"rows": [], "own": own} if own else None
    j = json.loads((C.EST / days[-1] / f"{sym}.json").read_text(encoding="utf-8"))
    t, E1, R1 = j.get("analyst_price_targets") or {}, j.get("earnings_estimate") or {}, j.get("revenue_estimate") or {}
    price = t.get("current") or (v and v[0])
    shares = v[1] * 1e7 / v[0] if v and v[0] and v[1] else None                # the count behind our own market value
    pl = f["pl"]["y"] if f else {"cols": [], "rows": []}
    last = lambda n: next((r["v"][-1] for r in pl["rows"] if r["name"] == n and r["v"]), None)
    s0, p0, e0 = last("Sales"), last("Net profit"), last("Profit a share, ₹")
    if e0 and v and v[0] and v[2] and v[2] > 0:                                # a split or bonus since the year was filed: put its profit a share on today's share count
        m = con.execute("SELECT value FROM vendor_fundamentals_snapshot WHERE isin = ? AND statement = 'profit-loss' AND line_item = 'EPS in Rs' AND period_label LIKE 'TTM%' ORDER BY snapshot_date DESC LIMIT 1", (isin,)).fetchone()
        k = v[0] / v[2] / m[0] if m and m[0] and m[0] > 0 else 1
        e0 = round(e0 * k, 2) if not .8 < k < 1.25 else e0
    ye, yr = (E1.get("0y") or {}).get("yearAgoEps"), (R1.get("0y") or {}).get("yearAgoRevenue")
    near = lambda a, b, w: bool(a and b) and abs(a / b - 1) < w
    same = near(yr and yr / 1e7, s0, .15) or near(ye, e0, .25)                 # the vendor's 'this year' follows the last year the company filed
    a1 = (R1.get("0y") or {}).get("avg")
    basis = near(yr / 1e7, s0, .15) if yr else bool(a1 and s0) and .85 < a1 / 1e7 / s0 < 2      # brokers count a lender's income after interest cost; the filing counts it before
    end = pl["cols"][-1]["name"].split() if pl["cols"] else None
    rows = []
    for n, (k, nm) in enumerate((("0y", "This year"), ("+1y", "Next year")), 1):
        e, r = E1.get(k) or {}, R1.get(k) or {}
        if e.get("avg") is None and r.get("avg") is None:
            continue
        eps, sales = e.get("avg"), r["avg"] / 1e7 if r.get("avg") and basis else None
        prof = eps * shares / 1e7 if eps and shares else None
        rows.append({"name": f"{end[0]} {int(end[1]) + n}" if same and end else nm, "sales": sales and round(sales), "eps": eps and round(eps, 1), "low": e.get("low") and round(e["low"], 1), "high": e.get("high") and round(e["high"], 1), "n": e.get("numberOfAnalysts"), "sn": r.get("numberOfAnalysts"),
                     "profit": prof and round(prof), "keep": round(100 * prof / sales, 1) if prof and sales else None, "pe": round(price / eps, 1) if eps and eps > 0 and price else None})
    if not rows:
        return {"rows": [], "own": own} if own else None
    z = rows[-1]
    yrs = len(rows)
    pa = lambda a, b: round(100 * ((b / a) ** (1 / yrs) - 1)) if a and b and a > 0 and b > 0 and same else None
    tpe = round(t["mean"] / z["eps"], 1) if t.get("mean") and z["eps"] and z["eps"] > 0 else None
    inr = lambda x: f"₹{x:,.0f}"
    must = []
    if z["sales"] and pa(s0, z["sales"]) is not None:
        must.append({"name": "Sales", "now": f"{inr(s0)} crore", "then": f"{inr(z['sales'])} crore", "why": f"{pa(s0, z['sales']):+d}% a year"})
    if z["eps"] and pa(e0, z["eps"]) is not None:
        must.append({"name": "Profit a share", "now": f"₹{e0:,.1f}", "then": f"₹{z['eps']:,.1f}", "why": f"{pa(e0, z['eps']):+d}% a year"})
    if z["keep"] and s0 and p0 and same:
        must.append({"name": "Kept from ₹100 of sales", "now": f"₹{100 * p0 / s0:.1f}", "then": f"₹{z['keep']:.1f}", "why": "if the number of shares stays the same"})
    if tpe and z["pe"]:
        must.append({"name": f"Price for ₹1 of {z['name']} profit, today and at the average target", "now": f"₹{z['pe']:.1f}", "then": f"₹{tpe:.1f}", "why": ""})
    out = []
    if T.one(con, "SELECT 1 FROM sqlite_master WHERE name = 'broker_view'") and price:
        seen = set()
        for b, g, h, u, p, at in con.execute("SELECT broker, target, headline, url, publisher, published_at FROM broker_view WHERE isin = ? AND target IS NOT NULL ORDER BY published_at DESC", (isin,)):
            if b in seen or BV.HIDDEN.search(f"{b} {h}") or not at or (T.now() - datetime.fromisoformat(at)).days > 365 or not .35 < g / price < 3:      # a target far from the price is a misread or predates a split
                continue
            seen.add(b)
            out.append({"broker": b, "target": g, "gap": round(100 * (g / price - 1), 1), "pe": round(g / z["eps"], 1) if z["eps"] and z["eps"] > 0 else None, "on": T.day(at[:10]), "url": u, "source": p})
    st = con.execute("SELECT status FROM estimate_basis WHERE symbol = ?", (sym,)).fetchone()
    note = "Yahoo's past sales for this company do not match the group accounts it files, so read these estimates against each other and not against the filed columns." if st and st[0] == "mismatch" else "Brokers count this company's sales in another way (a lender's income after interest cost, for example), so only their profit figures stand beside the filed ones." if a1 and s0 and not basis else ""
    return {"rows": rows, "same": same, "must": must, "target": t.get("mean") and {"mean": round(t["mean"]), "low": t.get("low") and round(t["low"]), "high": t.get("high") and round(t["high"]), "gap": round(100 * (t["mean"] / price - 1), 1) if price else None, "pe": tpe},
            "price": price, "brokers": out[:10], "own": own, "on": T.day(days[-1]), "note": note, "shares": shares and shares / 1e7, "base": {"sales": s0, "profit": p0, "eps": e0, "name": pl["cols"][-1]["name"] if pl["cols"] else ""}}


def books(con, isin):
    if DONE.exists():
        return done("books", "isin", isin) or {"found": False}
    r = con.execute("SELECT alias FROM entity_alias WHERE isin = ? AND alias_type = 'nse_symbol' LIMIT 1", (isin,)).fetchone()
    sym = r[0] if r else ""
    p = QU / f"{sym}.json"
    f = filed(sym, p.stat().st_mtime_ns if p.exists() else 0)
    lg = long_run(con, isin)
    if edition.hides("screener"):                                              # the paid version leaves Screener's own tables out
        lg = {**lg, "url": "", **{s: {**lg[s], "rows": []} for s in ("pl", "bs", "cf")}}
    if not f and not lg["pl"]["rows"]:
        return {"found": False, "error": "No statements on file for this company."}
    older = [{"name": n, "url": u} for n, u in con.execute("SELECT DISTINCT period_label, url FROM company_document WHERE isin = ? AND doc_type = 'annual_report' ORDER BY period_label DESC LIMIT 12", (isin,))]
    out = {"found": True, "isin": isin, "symbol": sym, "filed": f, "long": lg, "report": report_pages(isin), "older": older, "ahead": ahead(con, isin, sym, f),
           "notes": ["Company filings: figures as the company filed them with the exchange, from the first original filing of each period. A later restatement is not shown.",
                     "A balance sheet and a cash flow are filed twice a year, for March and September. The half-year cash flow covers six months.",
                     *([] if edition.hides("screener") else ["Ten years: Screener's tables, restated, so they are not what was known at the time."]),
                     "Money going out is shown with a minus. Lines the company left at zero are hidden.",
                     "Broker estimates are assumptions made by analysts, averaged by Yahoo. Nobody has filed them. Profit in crore is their profit a share times today's number of shares, and the price a target puts on ₹1 of profit is our arithmetic."]}
    T.assert_plain(out, skip=C.SKIP + ("url", "sub", "k", "source"))
    return out


def _selftest(con=None):
    assert [x[2] for x in part("Raised and paid back") if False] == [] and ("DividendsPaidClassifiedAsFinancingActivities", "-") in part("Raised and paid back")
    y = {"CashFlowsFromUsedInFinancingActivities": -30.0, "ProceedsFromBorrowingsClassifiedAsFinancingActivities": 20.0, "DividendsPaidClassifiedAsFinancingActivities": 50.0}
    a, g = signed(y)
    b, h = signed({**y, "DividendsPaidClassifiedAsFinancingActivities": -50.0})
    assert a["DividendsPaidClassifiedAsFinancingActivities"] == b["DividendsPaidClassifiedAsFinancingActivities"] == -50 and g["Raised and paid back"] == h["Raised and paid back"] == 0      # both ways of printing a payment
    assert signed({**y, "CashFlowsFromUsedInFinancingActivities": -29.0})[1]["Raised and paid back"] == -1                                   # a gap is reported, not hidden
    for s in SPEC.values():
        assert all(k in ("", "h", "t", "s", "n", "p", "-") for _, _, k in s)
    if con is None:
        return
    r = books(con, "INE066A01021")
    f = r["filed"]
    v = lambda st, per, name, col: next(x["v"] for x in f[st][per]["rows"] if x["name"] == name)[[c["name"] for c in f[st][per]["cols"]].index(col)]
    assert v("bs", "y", "Total assets", "Mar 2026") == 32163.56 and v("pl", "y", "Sales", "Mar 2026") == 23407.56 and v("cf", "y", "Dividends paid", "Mar 2026") == -1919.95       # read by hand from the filing of 2026-05-22
    assert all(c["url"].startswith("https://") for c in f["bs"]["y"]["cols"])


if __name__ == "__main__":
    con = sqlite3.connect(f"file:{(E.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    _selftest(con)
    print("ok")
