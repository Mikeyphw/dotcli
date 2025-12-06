#!/usr/bin/env python3
"""
Setup script for DotCLI - A command-line tool for managing dotfiles.
"""

from setuptools import setup, find_packages
import os

# Read the README if it exists
this_directory = os.path.abspath(os.path.dirname(__file__))
try:
    with open(os.path.join(this_directory, 'README.md'), encoding='utf-8') as f:
        long_description = f.read()
except FileNotFoundError:
    long_description = "A command-line tool for managing dotfiles with host-specific configurations."

setup(
    name="dotcli",
    version="0.1.0",
    author="Your Name",
    author_email="your.email@example.com",
    description="A command-line tool for managing dotfiles with host-specific configurations",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/yourusername/dotcli",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.6",
        "Programming Language :: Python :: 3.7",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
    ],
    python_requires=">=3.6",
    install_requires=[
        "rich>=10.0.0",
        "json5>=0.9.0",
    ],
    extras_require={
        "dev": [
            "pytest>=6.0.0",
            "black",
            "flake8",
        ],
    },
    entry_points={
        "console_scripts": [
            "dotcli=dotcli.__main__:main",
        ],
    },
    include_package_data=True,
    zip_safe=False,
)
