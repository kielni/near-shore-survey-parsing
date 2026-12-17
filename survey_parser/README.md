# Survey parser

The survey parser reads scanned frond pull-down data sheets from a Google Drive folder and adds their data to a Google Sheet.

## How it works

Every day at 6 pm Pacific, the parser:

1. **Finds new scans.** It lists the PDFs in the scans folder and skips any that already appear in the spreadsheet's `parsed` worksheet. It parsed up to 10 new scans per day, oldest first.
2. **Reads each page.** An OpenAI model looks at each page image and copies every box as written, without converting anything. It also notes which values it isn't sure it read correctly.
3. **Applies the sheet's conventions.** The parser turns what the model copied into values:
   - "E" is 11, so "E.3" is 11.3; a dash or "Ø" is 0.
   - A "*" next to a frond length marks a damaged stipe.
   - It matches the site code to the closest known site and fills in the site type and zone from the lab's site list.
   - It reads dates as YYYYMMDD and times as HH:MM.
   - Words written in a row, such as "DEAD", go in `notes`, and notes written outside the table go in the `notes` of the page's first row.
   - It leaves `observer` and `buddy` blank and puts the model's name in `name_of_data_enterer`.
4. **Writes the rows.** It adds the rows below the last row of the results worksheet and highlights uncertain results in light yellow. These are values where the model wasn't sure, the parser had to guess (a site code that matches no known site), or boxes with writing it couldn't read as a value. It then adds the scan to the `parsed` worksheet.
5. **Reports to Slack.** It posts one line per scan: the number of plants and rows, or the reason the scan failed. It also lists tag colors that have counts on the sheet but no column in the results worksheet.

If a scan fails, the parser leaves it out of the `parsed` worksheet and tries it again the next day.

## Setup

- **A Google Drive folder with the scans**, as PDFs. Each page needs its own header (site, date, depth units). The parser expects the pages sideways, as the lab's scanner saves them, and turns them upright.
- **A results spreadsheet** in Google Sheets with two worksheets:
  - a results worksheet whose first row holds these column names, in this order: `name_of_data_enterer`, `site`, `site_type`, `zone`, `date`, `observer`, `buddy`, `depth_units`, `plant_ID`, `depth`, `time`, `total_frond`, `number_grn`, `number_ylw`, `number_wht`, `number_blk`, `number_blue`, `frond`, `frond_length`, `damaged_stipe`, `notes`
  - a worksheet named `parsed` whose first row holds `id`, `name`, `parsed date`, `parsed rows`. The parser adds one row per scan it parses.
- **A Google service account** that can view the scans folder and edit the spreadsheet. See [Google service account](#google-service-account) and [Share the scans folder and results spreadsheet](#share-the-scans-folder-and-results-spreadsheet) below.
- **A Slack channel** for the daily report, and an incoming webhook for it. See [Let the Lambda function post to Slack](#let-the-lambda-function-post-to-slack).
- **An OpenAI API key.** OpenAI charges the account for each page the model reads.
- **An AWS account**, where the parser runs. A developer sets it up by following [aws/README.md](aws/README.md).

## Google service account

A service account is a Google account for a program instead of a person. The automated parser signs in as this account to read scanned forms from Google Drive and write results to Google Sheets. It can open only the files and folders that someone shares with its email address.

Use the service account whose JSON key you save as `service-account.json`. Its email address is the `client_email` value in that file.

To create a new one (skip this if you already have one):

1. In the Google Cloud console, pick or create a project, then turn on the **Google Drive API** and **Google Sheets API** for it (APIs & Services > Library). See [Enabling APIs](https://cloud.google.com/apis/docs/getting-started#enabling_apis).
2. Create the service account (IAM & Admin > Service Accounts > Create service account). It needs no project roles to read Drive or Sheets. See [Create service accounts](https://cloud.google.com/iam/docs/service-accounts-create).
3. Create a JSON key for it (the account's Keys tab > Add key > Create new key). Google downloads the key file once; treat it like a password and send it to the developer through a secure channel, not email or Slack. See [Create and delete service account keys](https://cloud.google.com/iam/docs/keys-create-delete).
4. Copy the account's email address (it ends in `.iam.gserviceaccount.com`) for the sharing steps below.

The parser uses gspread to work with Sheets; its docs describe the same steps: [gspread: For Bots: Using Service Account](https://docs.gspread.org/en/latest/oauth2.html#for-bots-using-service-account).

## Share the scans folder and results spreadsheet

Share files with the service account the same way you share with a colleague:

1. In Google Drive, right-click the scans folder > Share, paste the service account's email address, choose **Viewer**, uncheck **Notify people**, and click Share. Viewer access lets the parser read every file in the folder, including files added later.
2. Open the results spreadsheet > Share, paste the same email, and choose **Editor** so the parser can write rows.

See [Share files from Google Drive](https://support.google.com/drive/answer/2494822).

## Let the Lambda function post to Slack

Slack's **incoming webhook** gives a program a private web address; anything sent to that address shows up as a message in one channel.

1. Go to [api.slack.com/apps](https://api.slack.com/apps) > Create New App > From scratch. Name it (for example, "Kelp survey parser") and choose the workspace.
2. Under **Incoming Webhooks**, turn on Activate Incoming Webhooks.
3. Click **Add New Webhook to Workspace**, pick the channel for parser reports, and click Allow. A workspace admin may need to approve the app.
4. Copy the webhook URL (it starts with `https://hooks.slack.com/services/`). Anyone with this URL can post to the channel, so send it to the developer through a secure channel. The developer stores it in Parameter Store as a SecureString.

See [Sending messages using incoming webhooks](https://api.slack.com/messaging/webhooks).
