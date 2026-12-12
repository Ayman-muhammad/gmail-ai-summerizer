@echo off
echo Installing Gmail AI Summarizer dependencies...

:: Create virtual environment
python -m venv venv
call venv\Scripts\activate.bat

:: Install Python packages
pip install -r requirements.txt

:: Download NLTK data
python -c "import nltk; nltk.download('punkt'); nltk.download('stopwords')"

:: Download spaCy model
python -m spacy download en_core_web_sm

echo Installation complete! Activate with: venv\Scripts\activate.bat