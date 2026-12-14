# EngInventory
This is a standalone Windows desktop application for the School of Engineering that lets students and faculty borrow laboratory equipment and tools. 

## How to install app 
1. Download `Setup.exe` and double-click it.
2. If Windows shows **"Windows protected your PC"**, click **More info**, then **Run anyway**. This warning appears because the installer is not code-signed.
3. Follow the steps in the installer, then tick **Launch EngInventory** (or open it from the Start Menu).

No Python or other software is needed.

## First launch

- **First time only:** you will be asked to create the **administrator account**. Choose a username and a password of at least 8 characters, and remember them.
- Log in with that account. Students and faculty can sign up from the login window.
- Admins can add more users and admins in the **Users** tab.

## Your data

Everything is saved on your computer in `%LOCALAPPDATA%\EngInventory` (the database, pictures and logs), so it is kept when you update the app.

Admins can make a backup any time from **File > Back up data** and restore it with **File > Restore from backup**.

## Uninstall

Settings > Apps > EngInventory > Uninstall. Your data folder above is left in place.


## Category Handling
Each Category has their own serial No. which affects which category they will be placed in the table.
The admin must keep the SN, but change the Category (ESD, TOOL, MAINT, DIAG) and the 4 digits.

- ESD Protection - SN-ESD-0000
- Hand Tools - SN-TOOL-0000
- Diagnostic & Testing Tools - SN-MAINT-0000 
- Maintenance & Consumables - SN-DIAG-0000 

## Inserting an Image
When inserting an image, it must be an IMG/JPEG less than or equal to 2MB.




