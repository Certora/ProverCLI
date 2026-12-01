Authentication
==============

ProverCLI accepts two credentials for the Certora Data API:

1. A Certora API key in the ``CERTORAKEY`` environment variable.
2. A GitHub Actions OIDC token. Set ``CERTORA_GITHUB_OIDC=1`` to use it. The workflow needs
   ``permissions: id-token: write``.

If ``CERTORA_GITHUB_OIDC=1`` is set, ProverCLI uses OIDC, also when ``CERTORAKEY`` is set. If
neither credential is present, ``ProverOutputAPI()`` raises ``AuthenticationError``. Local mode
(``ProverOutputAPI(use_local=True)``) needs no credential.

Setup
-----

1. Install ProverCLI:

   .. code-block:: bash

      pip install certora-prover-cli

2. Create a Certora API key at https://app.certora.com and set it:

   .. code-block:: bash

      export CERTORAKEY="your-api-key"

3. Make sure that authentication works:

   .. code-block:: python

      from prover_output_utility import ProverOutputAPI

      api = ProverOutputAPI()
      user_info = api.who_am_i()
      print(f"Authenticated as: {user_info}")

The ``certora_key`` parameter of ``ProverOutputAPI`` is deprecated and ignored. Use the
``CERTORAKEY`` environment variable.

Handling Authentication Errors
-------------------------------

If authentication fails, you will receive an ``AuthenticationError``:

.. code-block:: python

   from prover_output_utility import ProverOutputAPI
   from prover_output_utility.exceptions import AuthenticationError

   try:
       api = ProverOutputAPI()
       violations = api.get_violated_rules("12345678")
   except AuthenticationError as e:
       print("Authentication failed!")
       print("Set CERTORAKEY, or set CERTORA_GITHUB_OIDC=1 in a GitHub Actions workflow.")
       print(f"Error details: {e}")

CI/CD Environments
------------------

In GitHub Actions, ProverCLI can authenticate with the OIDC token of the workflow. The job needs
the ``id-token: write`` permission, and the step sets ``CERTORA_GITHUB_OIDC=1``:

.. code-block:: yaml

   name: Verify Contracts

   on: [push, pull_request]

   jobs:
     verify:
       runs-on: ubuntu-latest
       permissions:
         id-token: write
         contents: read
       steps:
         - uses: actions/checkout@v4

         - name: Set up Python
           uses: actions/setup-python@v5
           with:
             python-version: '3.12'

         - name: Install dependencies
           run: pip install certora-prover-cli

         - name: Run verification
           run: python verify_script.py
           env:
             CERTORA_GITHUB_OIDC: "1"

On other CI platforms, store the API key as a secret and expose it as ``CERTORAKEY``.

Checking Current User
---------------------

To check which user you are authenticated as:

.. code-block:: python

   from prover_output_utility import ProverOutputAPI

   api = ProverOutputAPI()
   user_info = api.who_am_i()

   print(f"User ID: {user_info.get('user_id')}")
   print(f"Email: {user_info.get('email')}")
   print(f"Organization: {user_info.get('organization')}")

Security Best Practices
-----------------------

1. **Never commit credentials**: Do not hardcode API keys in your code.
2. **Prefer OIDC in GitHub Actions**: The token is short-lived and needs no stored secret.
3. **Rotate API keys**: Periodically rotate your Certora API key.
4. **Use environment-specific credentials**: Use different credentials for development, staging, and production.
5. **Limit scope**: Use credentials with minimal required permissions.

Troubleshooting
---------------

Authentication fails with "Invalid credentials"
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

1. Make sure that ``CERTORAKEY`` holds a valid Certora API key from https://app.certora.com.
2. For OIDC, make sure that ``CERTORA_GITHUB_OIDC=1`` is set and that the workflow has
   ``permissions: id-token: write``.
3. Check that you have valid Certora account access.

Cannot access jobs
^^^^^^^^^^^^^^^^^^

Make sure you have permission to access the specific job:

- You must be the owner of the job, or
- The job must be from a project you have access to

.. code-block:: python

   from prover_output_utility import ProverOutputAPI
   from prover_output_utility.exceptions import JobNotFoundError

   api = ProverOutputAPI()

   try:
       violations = api.get_violated_rules("12345678")
   except JobNotFoundError:
       print("Job not found or you don't have permission to access it")
