# ITGC Testing Automation

A Streamlit-based application for automating IT General Controls (ITGC) testing workflows, including evidence tagging and workpaper generation.

## Prerequisites

- Python 3.8 or higher
- pip (Python package installer)

## Virtual Environment Setup

### Creating a Virtual Environment

1. **Navigate to the project directory:**
   ```bash
   cd /Users/sunilmishra/Work/itgc_app.poc
   ```

2. **Create a virtual environment:**
   ```bash
   python3 -m venv venv
   ```
   
   This creates a `venv` directory containing the virtual environment.

### Activating the Virtual Environment

**On macOS/Linux:**
```bash
source venv/bin/activate
```

**On Windows:**
```bash
venv\Scripts\activate
```

When activated, you'll see `(venv)` at the beginning of your terminal prompt.

### Installing Dependencies

Once the virtual environment is activated, install the required packages:

```bash
pip install -r requirements.txt
```

This will install all dependencies including:
- streamlit
- langchain-core
- langchain-openai
- boto3
- PyMuPDF
- pandas
- openpyxl
- Pillow
- python-dotenv
- python-docx
- docx2pdf

### Deactivating the Virtual Environment

When you're done working, deactivate the virtual environment:

```bash
deactivate
```

## Environment Variables

Create a `.env` file in the project root directory with the following variables:

```env
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4o-mini
AWS_DEFAULT_REGION=us-east-1  # Optional, for AWS Textract
```

**Note:** The `.env` file is optional. You can also set environment variables directly in your shell or system settings.

## AWS Textract Setup (Optional)

AWS Textract is used for extracting text from image files (PNG, JPG, etc.) uploaded as evidence. The application will work without Textract, but image text extraction will not be available.

### Prerequisites

- An AWS account with access to AWS Textract
- AWS credentials configured on your system

### Step 1: Install AWS CLI (Recommended)

The easiest way to configure AWS credentials is using the AWS CLI:

1. **Install AWS CLI:**
   ```bash
   # On macOS (using Homebrew)
   brew install awscli
   
   # On Linux
   pip install awscli
   
   # On Windows
   # Download and run the AWS CLI MSI installer from:
   # https://aws.amazon.com/cli/
   ```

2. **Configure AWS credentials:**
   ```bash
   aws configure
   ```
   
   You'll be prompted to enter:
   - **AWS Access Key ID**: Your AWS access key
   - **AWS Secret Access Key**: Your AWS secret key
   - **Default region name**: e.g., `us-east-1` (or your preferred region)
   - **Default output format**: You can leave this as `json` or press Enter

### Step 2: Alternative - Environment Variables

If you prefer not to use AWS CLI, you can set AWS credentials as environment variables:

**On macOS/Linux:**
```bash
export AWS_ACCESS_KEY_ID=your_access_key_here
export AWS_SECRET_ACCESS_KEY=your_secret_key_here
export AWS_DEFAULT_REGION=us-east-1
```

**On Windows (PowerShell):**
```powershell
$env:AWS_ACCESS_KEY_ID="your_access_key_here"
$env:AWS_SECRET_ACCESS_KEY="your_secret_key_here"
$env:AWS_DEFAULT_REGION="us-east-1"
```

**Or add to your `.env` file:**
```env
AWS_ACCESS_KEY_ID=your_access_key_here
AWS_SECRET_ACCESS_KEY=your_secret_key_here
AWS_DEFAULT_REGION=us-east-1
```

### Step 3: Create IAM User and Policy

1. **Log in to AWS Console** and navigate to IAM (Identity and Access Management)

2. **Create a new IAM user:**
   - Go to IAM → Users → Add users
   - Enter a username (e.g., `textract-user`)
   - Select "Access key - Programmatic access"
   - Click "Next"

3. **Attach permissions:**
   - Select "Attach policies directly"
   - Search for and select `AmazonTextractFullAccess` (or create a custom policy with minimal permissions)
   - Click "Next" and then "Create user"

4. **Save credentials:**
   - **Important**: Save the Access Key ID and Secret Access Key immediately
   - These credentials will be used in Step 1 or Step 2 above

### Step 4: Verify Configuration

Test your AWS Textract setup:

```bash
# Test AWS credentials
aws sts get-caller-identity

# Test Textract access (optional)
aws textract detect-document-text --document '{"Bytes": "..."}' --region us-east-1
```

### Notes

- **Region Configuration**: The application uses the `AWS_DEFAULT_REGION` environment variable. If not set, it defaults to `us-east-1`. You can override this in your `.env` file.
- **File Size Limit**: Textract synchronous API supports files up to 5MB. Larger files require using S3 with asynchronous Textract (not currently implemented).
- **Costs**: AWS Textract charges per page processed. Check [AWS Textract Pricing](https://aws.amazon.com/textract/pricing/) for current rates.
- **Optional Feature**: The application will run without AWS Textract configured, but image text extraction will show error messages.

## Running the Application

1. **Activate the virtual environment** (if not already activated):
   ```bash
   source venv/bin/activate
   ```

2. **Run the Streamlit app:**
   ```bash
   streamlit run app3.py
   ```

3. **Access the application:**
   The app will automatically open in your default web browser at `http://localhost:8501`

## Project Structure

```
itgc_app.poc/
├── app3.py                                    # Main Streamlit application
├── requirements.txt                           # Python dependencies
├── audit_evidence_tagger_prompt_with_sample_id.txt  # Evidence tagging prompt
├── ITGC_Workpaper_Generator_Prompt_v2.txt     # Workpaper generation prompt
├── README.md                                  # This file
└── venv/                                      # Virtual environment (created after setup)
```

## Features

- **Control Selection**: Choose from predefined ITGC controls
- **Evidence Upload**: Upload multiple evidence files (PDF, DOCX, XLSX, images, etc.)
- **Mapping Sheet**: Upload Excel mapping files linking samples to evidence files
- **Evidence Register**: Automatically generate evidence registers using AI
- **Per-Sample Testing**: Generate detailed test results for each sample
- **Screenshot Generation**: Extract and display relevant sections from evidence files

## Troubleshooting

### Virtual Environment Issues

- **If `python3` command not found:** Try using `python` instead
- **If `venv` module not found:** Install it with `pip install virtualenv` or use `python -m venv venv`
- **Permission errors:** On macOS/Linux, you may need to use `python3 -m venv venv` or adjust permissions

### Dependency Issues

- **If installation fails:** Make sure your virtual environment is activated
- **For package conflicts:** Consider using `pip install --upgrade pip` first
- **Missing system libraries:** Some packages (like PyMuPDF) may require system-level libraries

### Application Issues

- **OpenAI API errors:** Verify your `OPENAI_API_KEY` is set correctly
- **File upload errors:** Ensure uploaded files match the expected formats
- **Import errors:** Make sure all dependencies are installed in the virtual environment

## Additional Notes

- The application uses OpenAI's API for AI-powered evidence tagging and workpaper generation
- Logs are written to `app_log.log` in the project directory
- Generated workpapers and evidence registers can be downloaded as JSON files

## Support

For issues or questions, please refer to the project documentation or contact the development team.

