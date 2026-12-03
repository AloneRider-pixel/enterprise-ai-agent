"""One-off generator for the synthetic support knowledge base and the question set.

Every fact below is invented for this fictional company. Questions are written as
paraphrases of the facts rather than copies, so retrieval is not a pure string match.
Run: python evaluation/build_kb.py  (writes evaluation/kb/*.md and evaluation/ragas_eval_set.jsonl)
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
KB = {
 "refunds": ("Refund Policy", [
  ("Customers can request a full refund within 30 days of purchase.", "How long after buying can I ask for my money back?"),
  ("Only orders in delivered or shipped status are eligible for a refund.", "Which order statuses qualify for a refund?"),
  ("Digital items that have been activated cannot be refunded.", "Can I get a refund on a digital item I already activated?"),
  ("Approved refunds are processed within 5 business days.", "How many working days does it take to process an approved refund?"),
 ]),
 "shipping": ("Shipping", [
  ("Standard shipping takes 5 to 7 business days and costs $4.99.", "What does standard delivery cost and how long does it take?"),
  ("Express shipping takes 2 business days and costs $14.99.", "How fast is express delivery and what is the price?"),
  ("Orders over $75 qualify for free standard shipping.", "What order total gets me free standard shipping?"),
  ("We ship to the United States, Canada and the United Kingdom only.", "Which countries do you deliver to?"),
 ]),
 "plans": ("Subscription Plans", [
  ("The Starter plan costs $29.99 per month and includes email support.", "How much is the Starter plan and what support does it include?"),
  ("The Pro plan costs $99.99 per month and includes priority support.", "What is the monthly price of Pro?"),
  ("The Enterprise plan costs $499.99 per month per license and includes a dedicated support manager.", "Which plan comes with a dedicated support manager?"),
  ("Annual billing gives a 15 percent discount on any plan.", "Is there a discount if I pay yearly?"),
 ]),
 "api": ("API Limits", [
  ("The Standard plan allows 100 API requests per minute.", "How many API calls per minute does the Standard plan permit?"),
  ("The Enterprise plan allows 1000 API requests per minute.", "What is the per-minute API cap for Enterprise?"),
  ("Every API response includes rate limit headers showing the remaining quota.", "How can I see how much of my API quota is left?"),
  ("Requests over the limit receive an HTTP 429 status code.", "What status code do I get when I exceed the rate limit?"),
 ]),
 "password": ("Account Access", [
  ("Password reset links expire after 24 hours.", "How long is a password reset link valid?"),
  ("Accounts are locked for 15 minutes after 5 failed sign-in attempts.", "What happens after several wrong password attempts?"),
  ("Two-factor authentication can be enabled from the Security tab in account settings.", "Where do I turn on two-factor authentication?"),
 ]),
 "invoices": ("Billing and Invoices", [
  ("Invoices are emailed on the first day of each billing cycle.", "When do invoices get sent out?"),
  ("Payments are accepted by credit card and bank transfer; bank transfer is available only on annual plans.", "Can I pay by bank transfer on a monthly plan?"),
  ("Failed card payments are retried automatically three times over seven days.", "How often is a failed card payment retried?"),
  ("VAT invoices can be downloaded as PDF from the Billing page.", "Where can I download a VAT invoice?"),
 ]),
 "cancel": ("Cancellation", [
  ("A subscription can be cancelled at any time and stays active until the end of the paid period.", "If I cancel, when does my access end?"),
  ("Cancelling does not trigger a prorated refund for the unused part of the period.", "Do I get money back for the unused days after cancelling?"),
  ("Account data is kept for 60 days after cancellation and then permanently deleted.", "How long is my data stored after I cancel?"),
 ]),
 "support": ("Support Hours", [
  ("Email support replies within 1 business day on Starter.", "How quickly does Starter email support respond?"),
  ("Pro customers get priority replies within 4 business hours.", "What is the response time for Pro support?"),
  ("Phone support is open Monday to Friday, 9am to 6pm Eastern Time, for Enterprise only.", "When can Enterprise customers call support?"),
 ]),
 "security": ("Security and Privacy", [
  ("Customer data is encrypted at rest with AES-256 and in transit with TLS 1.2 or higher.", "How is stored customer data encrypted?"),
  ("Audit logs are retained for 12 months.", "How long do you keep audit logs?"),
  ("Data exports are available on request and delivered within 10 business days.", "How long does a data export request take?"),
 ]),
 "orders": ("Order Management", [
  ("Orders can be cancelled free of charge until they move to shipped status.", "Until when can I cancel an order without a fee?"),
  ("Tracking numbers are emailed once an order ships and begin with the prefix TRK.", "What prefix do tracking numbers start with?"),
  ("Address changes are possible only while the order is in processing status.", "Can I change my delivery address after the order ships?"),
 ]),
 "returns": ("Returns of Physical Items", [
  ("Physical items can be returned within 14 days of delivery in original packaging.", "What is the return window for physical goods?"),
  ("Return shipping is free for defective items and costs $6.99 otherwise.", "Who pays for return shipping if the item is defective?"),
  ("Exchanges are shipped within 3 business days of receiving the returned item.", "How soon is an exchange sent after you receive my return?"),
 ]),
 "teams": ("Team Accounts", [
  ("The Pro plan includes up to 10 team members; additional seats cost $8 per month.", "How many users are included in Pro and what do extra seats cost?"),
  ("Team admins can assign the roles Owner, Admin and Viewer.", "Which roles can team admins assign?"),
  ("Only the Owner role can change billing details or delete the workspace.", "Who is allowed to delete a workspace?"),
 ]),
 "integrations": ("Integrations", [
  ("Native integrations are available for Slack, Jira and Salesforce.", "Which tools have native integrations?"),
  ("Webhooks retry failed deliveries up to 5 times with exponential backoff.", "How many times are failed webhook deliveries retried?"),
  ("Single sign-on through SAML 2.0 is available on the Enterprise plan only.", "Is SAML single sign-on available on Pro?"),
 ]),
}
kb_dir = HERE / "kb"
kb_dir.mkdir(exist_ok=True)
rows = []
for doc_id, (title, facts) in KB.items():
    body = f"# {title}\n\n" + "\n\n".join(f for f, _ in facts) + "\n"
    (kb_dir / f"{doc_id}.md").write_text(body, encoding="utf-8")
    for fact, question in facts:
        rows.append({"question": question, "reference_context": fact, "source": f"{doc_id}.md"})
with open(HERE / "ragas_eval_set.jsonl", "w", encoding="utf-8") as fh:
    for r in rows:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
print(len(KB), "documents,", len(rows), "questions")
