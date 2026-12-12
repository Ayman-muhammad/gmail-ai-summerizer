# setup.py
from setuptools import setup
from setuptools.command.install import install
import nltk
import subprocess
import sys

class PostInstallCommand(install):
    def run(self):
        install.run(self)
        # Download NLTK data
        nltk.download('punkt')
        nltk.download('stopwords')
        # Install spaCy model
        subprocess.check_call([sys.executable, "-m", "spacy", "download", "en_core_web_sm"])

setup(
    cmdclass={
        'install': PostInstallCommand,
    },
)
