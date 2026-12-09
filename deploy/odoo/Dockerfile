# Odoo 20 plus the Python packages the Orderkoll module needs.
FROM odoo:20.0
USER root
RUN pip3 install --no-cache-dir --break-system-packages pdfplumber pypdf openpyxl
USER odoo
