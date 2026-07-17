#!/usr/bin/env python3
"""Compatibility setup.py for pip/setuptools source installs."""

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
    author="Mike",
    description="A command-line tool for managing dotfiles with host-specific configurations",
    long_description=long_description,
    long_description_content_type="text/markdown",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
    ],
    python_requires=">=3.9",
    install_requires=[
        "rich>=10.0.0",
        "ruamel-yaml>=0.18.0",
        "json5>=0.9.0",
    ],
    extras_require={
        "web": [
            "fastapi>=0.115.0,<1.0",
            "jinja2>=3.1.0,<4.0",
            "uvicorn>=0.30.0,<1.0",
            "python-multipart>=0.0.9,<1.0",
            "pydantic>=2.12.5,<3.0",
            "pydantic-core>=2.41.5,<3.0",
        ],
        "dev": [
            "pytest>=8.0.0",
            "black>=25.0.0",
            "flake8>=7.0.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "dotcli=dotcli.__main__:main",
            "dotcli-web=dotcli.web.server:main",
        ],
    },
    include_package_data=True,
    zip_safe=False,
)
