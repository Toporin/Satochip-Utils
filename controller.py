import base64
import binascii
import hashlib
import json
import logging
import math
import sys
import threading

import cbor2 # for cashu
from configparser import ConfigParser
from os import urandom, path, getcwd
from typing import Dict, Any, Optional
from mnemonic import Mnemonic
from pysatochip.CardConnector import (CardConnector, UninitializedSeedError, UnexpectedSW12Error, PinBlockedError,
                                      UnsupportedFeatureError)
from pysatochip.JCconstants import STATE_SEALED, STATE_UNSEALED, STATE_UNINITIALIZED, DIC_CODE_BY_ASSET, SIZE_CONTRACT, \
    SIZE_TOKENID, SIZE_DATA, SIZE_UNLOCK_COUNTER, SIZE_UNLOCK_SECRET, SEEDKEEPER_PASSWORD_SUBTYPE_LABEL_WITH_META
from pysatochip.CardDataParser import encode_password_label
from pycryptotools.coins import UnsupportedCoin, Bitcoin, BitcoinCash, Litecoin, Ethereum, EthereumClassic, \
    Counterparty, Polygon

from constants import INS_DIC, RES_DIC, TYPE_PASSWORD, TYPE_MASTERSEED, TYPE_DATA, TYPE_DESCRIPTOR, TYPE_PUBKEY, \
    TYPE_BIP39_MNEMONIC, TYPE_ELECTRUM_MNEMONIC, TYPE_2FA_SECRET, TYPE_MASTER_PASSWORD, TYPE_CREDIT_CARD, TYPE_IDENTITY, \
    TYPE_DIC, \
    DEBUG_ADDR, \
    STATUS_DIC, STATUS_COLOR_DIC, \
    COIN_DICT, NDEF_MIN_PROTOCOL_VERSION, NDEF_POLICY_DISABLED, NDEF_POLICY_STATIC, NDEF_POLICY_DYNAMIC, NDEF_EMPTY_TAG
import creditCard
import passwordDerivation
import seedkeeperIdentity
from utils import get_config_path, get_master_fingerprint, bip39_mnemonic_to_seed, electrum_mnemonic_to_seed, \
    ndef_describe

logger = logging.getLogger(__name__)

DEBUG_EXPLORER = False

class Controller:

    def __init__(self, view):
        self.view = view
        self.view.controller = self

        try:
            self.cc = CardConnector(self)
            logger.info("CardConnector initialized successfully.")
        except Exception as ex:
            self.cc = None
            self.cardconnector_error = ex
            logger.error(f"Failed to initialize CardConnector {ex}", exc_info=True)

        # get apikeys from file
        self.apikeys = {}
        if getattr(sys, 'frozen', False ):
            # running in a bundle
            self.pkg_dir = sys._MEIPASS # for pyinstaller
        else:
            # running live
            self.pkg_dir = path.split(path.realpath(__file__))[0]
        apikeys_path = path.join(self.pkg_dir, "api_keys.ini")
        logger.info(f'apikeys_path: {apikeys_path}')
        config = ConfigParser()
        if path.isfile(apikeys_path):
            config.read(apikeys_path)
            if config.has_section('APIKEYS'):
                self.apikeys = config['APIKEYS']
                # for key in config['APIKEYS']:
                #     print(key)
                #     print(config['APIKEYS'][key])

        # card infos
        self.card_status = None
        self.authentikey = None

        # satodime
        self.satodime_status = None
        self.satodime_nb_vaults = 0 # None?
        self.satodime_vaults_status = []
        self.satodime_vaults_event = []
        self.satodime_vaults_info = []
        self.satodime_vaults_coin_info = []
        self.satodime_vaults_asset_list = []
        # balances are fetched from blockchain explorers in background threads (see
        # satodime_fetch_balance_async); the generation identifies the inserted card so that
        # results arriving after the card is removed are discarded
        self.satodime_vaults_fetch_pending = []
        self.satodime_fetch_generation = 0
        self._satodime_fetch_lock = threading.Lock()

    def get_card_status(self):
        if self.cc.card_present:
            logger.debug("In get_card_status")
            try:
                response, sw1, sw2, self.card_status = self.cc.card_get_status()
                logger.debug(f"Card satus: {self.card_status}")
            except Exception as e:
                logger.error(f"Failed to retrieve card status: {e}")
                self.card_status = None
        else:
            self.card_status = None
        return self.card_status

    def request(self, request_type, *args):
        logger.debug(str(request_type))

        method_to_call = getattr(self.view, request_type)
        reply = method_to_call(*args)
        return reply

    def setup_card_pin(self, pin, pin_confirm):
        if pin:
            if 4 <= len(pin) <= 16:
                if pin == pin_confirm:
                    self.card_setup_native_pin(pin)
                else:
                    logger.warning("Setup my card PIN: PINs do not match.")
                    self.view.show('ERROR', "Pin and pin confirm do not match!", 'Ok',
                                   None, "./pictures_db/error_popup_red.png")
            else:
                logger.warning("Setup my card PIN: wrong PIN size.")
                self.view.show("ERROR",
                               "Pin must contain between 4 and 16 characters",
                               'Ok', None,
                               "./pictures_db/error_popup_red.png")
        else:
            self.view.show("ERROR", "You have to set up a PIN to continue.", 'Ok',
                           None, "./pictures_db/error_popup_red.png")

    def change_card_pin(self, current_pin, new_pin, new_pin_confirm):
        try:
            if self.cc.card_present and self.cc.card_type != "Satodime":

                if len(new_pin) < 4:
                    logger.warning("New PIN is too short.")
                    self.view.show("ERROR",
                                   "Pin must contain at least 4 characters", 'Ok',
                                   None, "./pictures_db/error_popup_red.png")

                if new_pin != new_pin_confirm:
                    logger.warning("New PINs do not match.")
                    self.view.show("WARNING",
                                   "The PIN values do not match! Please type PIN again!",
                                   "Ok", None,
                                   "./pictures_db/error_popup_red.png")
                else:
                    current_pin = list(current_pin.encode('utf8'))
                    new_pin = list(new_pin.encode('utf8'))
                    (response, sw1, sw2) = self.cc.card_change_PIN(0, current_pin, new_pin)
                    if sw1 == 0x90 and sw2 == 0x00:
                        logger.info("PIN changed successfully.")
                        msg = "PIN changed successfully!"
                        self.view.show("SUCCESS", msg, 'Ok',
                                       None, "./pictures_db/success_popup_green.png")
                        self.view.show_start_frame()
                    else:
                        logger.error(f"Failed to change PIN with error code: {hex(sw1)}{hex(sw2)}")
                        msg = f"Failed to change PIN with error code: {hex(sw1)}{hex(sw2)}"
                        self.view.show("ERROR", f"{msg}\n Probably too long", 'Ok',
                                       None, "./pictures_db/error_popup_red.png")
        except Exception as e:
            logger.error(f"Error changing PIN: {e}")
            self.view.show("ERROR", "Failed to change PIN.", "Ok",
                           None, "./pictures_db/error_popup_red.png")

    def import_seed(self, mnemonic, passphrase=None):
        """Import a seed (and optional passphrase) into a Satochip"""
        try:
            MNEMONIC = Mnemonic(language="english")
            if MNEMONIC.check(mnemonic):  # check that seed is valid
                logger.info("Imported seed is valid.")
                if passphrase is not None:
                    if passphrase in ["", " ", "Type your passphrase here"]:  # todo?
                        logger.error("Passphrase is blank or empy")
                        self.view.show('WARNING',
                                       'Wrong passphrase: incorrect or blank',
                                       'Ok', None,
                                       "./pictures_db/error_popup_red.png")
                    else:
                        seed = Mnemonic.to_seed(mnemonic, passphrase)
                        self.card_setup_native_seed(seed)
                else:
                    seed = Mnemonic.to_seed(mnemonic)
                    self.card_setup_native_seed(seed)
            else:
                logger.warning("Imported seed is invalid!")
                self.view.show('WARNING',
                               "Warning!\nInvalid BIP39 seedphrase, please retry.",
                               'Ok', None,
                               "./pictures_db/error_popup_red.png")

        except Exception as e:
            logger.error(f"Error while importing seed: {e}")
            self.view.show("ERROR", "Failed to import seed.", "Ok", None,
                           "./pictures_db/error_popup_red.png")

    def edit_label(self, label, on_success=None):
        try:
            logger.debug(f"New label to set: {label}")

            if len(label.encode('utf8')) > 64:
                raise ValueError("Label should be max 64 bytes")

            (response, sw1, sw2) = self.cc.card_set_label(label)
            if sw1 == 0x90 and sw2 == 0x00:
                logger.info(f"New label set successfully: {label}")
                self.view.show("SUCCESS",
                               f"New label set successfully",
                               "Ok", on_success if on_success else self.view.show_start_frame,
                               "./pictures_db/success_popup_green.png")
            elif sw1 == 0x9c and sw2 == 0x04:
                logger.warning(f"Failed to set label (code {hex(sw1*256+sw2)})")
                if self.cc.card_type == "Satodime":
                    self.view.show("ERROR", f"Failed to set label. Take the card ownership first (code {hex(sw1 * 256 + sw2)})",
                                   "Ok", None, "./pictures_db/error_popup_red.png")
                else:
                    self.view.show("ERROR", f"Failed to set label. The card is not setup (code {hex(sw1 * 256 + sw2)})",
                                   "Ok", None, "./pictures_db/error_popup_red.png")
            else:
                logger.warning(f"Failed to set label (code {hex(sw1*256+sw2)})")
                self.view.show("ERROR", f"Failed to set label (code {hex(sw1*256+sw2)})", "Ok",
                               None, "./pictures_db/error_popup_red.png")

        except Exception as e:
            logger.error(f"Failed to edit label: {e}")
            self.view.show("ERROR", f"Failed to edit label: {e}", "Ok", None,
                           "./pictures_db/error_popup_red.png")

    def set_nfc_policy(self, policy, on_success=None):
        try:
            logger.debug(f"New NFC policy to set: {policy}")

            if policy not in (0, 1, 2):  # 0:NFC_ENABLED, 1:NFC_DISABLED, 2:NFC_BLOCKED
                raise ValueError("NFC policy should be 0 (enabled), 1 (disabled) or 2 (blocked)")

            (response, sw1, sw2) = self.cc.card_set_nfc_policy(policy)
            if sw1 == 0x90 and sw2 == 0x00:
                logger.info(f"New NFC policy set successfully: {policy}")
                self.cc.nfc_policy = policy
                self.view.show("SUCCESS",
                               f"New NFC policy set successfully",
                               "Ok", on_success if on_success else self.view.show_start_frame,
                               "./pictures_db/success_popup_green.png")
            elif sw1 == 0x6D and sw2 == 0x00:
                logger.warning(f"Failed to set NFC policy: operation not supported on this card (code {hex(sw1 * 256 + sw2)})")
                self.view.show("ERROR", f"Failed to set NFC policy: operation not supported (code {hex(sw1 * 256 + sw2)})", "Ok",
                               None, "./pictures_db/error_popup_red.png")
            else:
                logger.warning(f"Failed to set new NFC policy (code {hex(sw1*256+sw2)})")
                self.view.show("ERROR", f"Failed to set NFC policy (code {hex(sw1*256+sw2)})", "Ok",
                               None, "./pictures_db/error_popup_red.png")

        except Exception as e:
            logger.error(f"Failed to set NFC policy: {e}")
            self.view.show("ERROR", f"Failed to set NFC policy: {e}", "Ok", None,
                           "./pictures_db/error_popup_red.png")

    def is_ndef_supported(self, protocol_version=None):
        """Check from the card type and version whether the card supports NDEF configuration"""
        if not self.cc.card_present:
            return False
        min_version = NDEF_MIN_PROTOCOL_VERSION.get(self.cc.card_type)
        if min_version is None:
            return False
        if protocol_version is None:
            response, sw1, sw2, card_status = self.cc.card_get_status()
            protocol_version = card_status.get('protocol_version', 0)
        return protocol_version >= min_version

    def get_card_ndef_status(self, protocol_version=None):
        """
        Returns (status, description) where status is 'unsupported', 'disabled', 'dynamic', 'enabled' or 'error'.
        For Satochip, Seedkeeper and Satocash, the PIN must be verified beforehand.
        """
        if not self.is_ndef_supported(protocol_version):
            return "unsupported", None
        try:
            if self.cc.card_type == "Satodime":
                response, sw1, sw2, ndef_policy, ndef_bytes = self.cc.card_get_ndef_v2()
                if ndef_policy == NDEF_POLICY_DISABLED:
                    return "disabled", None
                elif ndef_policy == NDEF_POLICY_DYNAMIC:
                    return "dynamic", None
            else:
                response, sw1, sw2, ndef_bytes = self.cc.card_get_ndef()
                if sw1 == 0x6D and sw2 == 0x00:
                    return "unsupported", None
                elif sw1 != 0x90 or sw2 != 0x00:
                    return "error", f"code {hex(sw1 * 256 + sw2)}"
            description = ndef_describe(ndef_bytes)
            if description is None:
                return "disabled", None
            return "enabled", description
        except UnsupportedFeatureError:
            return "unsupported", None
        except Exception as e:
            logger.error(f"Failed to get NDEF: {e}", exc_info=True)
            return "error", str(e)

    def set_card_ndef(self, ndef_bytes, ndef_policy=NDEF_POLICY_STATIC, on_success=None):
        """
        Set the NDEF data file ([NLEN(2b) | NDEF message]) of the card.
        ndef_policy is only used for Satodime (other cards are disabled by setting an empty NDEF tag).
        """
        try:
            if not self.is_ndef_supported():
                raise ValueError(f"NDEF is not supported by this {self.cc.card_type}")

            if self.cc.card_type == "Satodime":
                # disabled and dynamic policies do not use NDEF data
                if ndef_policy != NDEF_POLICY_STATIC:
                    ndef_bytes = b""
                if len(ndef_bytes) > 255:
                    raise ValueError(f"NDEF data too long ({len(ndef_bytes)} bytes, max 255 bytes)")
                logger.debug(f"New NDEF to set: policy {ndef_policy} data {ndef_bytes.hex()}")
                (response, sw1, sw2) = self.cc.card_set_ndef_v2(ndef_bytes, ndef_policy)
                if sw1 == 0x90 and sw2 == 0x00:
                    # the card increments the unlock counter on each NDEF update
                    self.cc.satodime_increment_unlock_counter()
            else:
                if ndef_policy == NDEF_POLICY_DISABLED:
                    ndef_bytes = NDEF_EMPTY_TAG
                elif ndef_policy != NDEF_POLICY_STATIC:
                    raise ValueError(f"Dynamic NDEF is not supported by {self.cc.card_type}")
                if len(ndef_bytes) > 255:
                    raise ValueError(f"NDEF data too long ({len(ndef_bytes)} bytes, max 255 bytes)")
                logger.debug(f"New NDEF to set: {ndef_bytes.hex()}")
                (response, sw1, sw2) = self.cc.card_set_ndef(ndef_bytes)

            if sw1 == 0x90 and sw2 == 0x00:
                logger.info("New NDEF set successfully")
                self.view.show("SUCCESS",
                               "New NDEF set successfully",
                               "Ok", on_success if on_success else self.view.show_start_frame,
                               "./pictures_db/success_popup_green.png")
            elif sw1 == 0x9C and sw2 in (0x50, 0x51):
                logger.warning(f"Failed to set NDEF: ownership required (code {hex(sw1 * 256 + sw2)})")
                self.view.show("ERROR",
                               f"Failed to set NDEF. Take the card ownership first (code {hex(sw1 * 256 + sw2)})",
                               "Ok", None, "./pictures_db/error_popup_red.png")
            elif sw1 == 0x9C and sw2 == 0x06:
                logger.warning(f"Failed to set NDEF: PIN required (code {hex(sw1 * 256 + sw2)})")
                self.view.show("ERROR", f"Failed to set NDEF: PIN required (code {hex(sw1 * 256 + sw2)})",
                               "Ok", None, "./pictures_db/error_popup_red.png")
            elif sw1 == 0x6D and sw2 == 0x00:
                logger.warning(f"Failed to set NDEF: operation not supported (code {hex(sw1 * 256 + sw2)})")
                self.view.show("ERROR", f"Failed to set NDEF: operation not supported (code {hex(sw1 * 256 + sw2)})",
                               "Ok", None, "./pictures_db/error_popup_red.png")
            else:
                logger.warning(f"Failed to set NDEF (code {hex(sw1 * 256 + sw2)})")
                self.view.show("ERROR", f"Failed to set NDEF (code {hex(sw1 * 256 + sw2)})", "Ok",
                               None, "./pictures_db/error_popup_red.png")

        except Exception as e:
            logger.error(f"Failed to set NDEF: {e}")
            self.view.show("ERROR", f"Failed to set NDEF: {e}", "Ok", None,
                           "./pictures_db/error_popup_red.png")

    def reset_seed(self, on_success=None):
        try:
            logger.info("Resetting card seed")

            if self.cc.pin is None:
                raise ValueError("PIN required to reset the seed")

            (response, sw1, sw2) = self.cc.card_reset_seed(self.cc.pin)
            if sw1 == 0x90 and sw2 == 0x00:
                logger.info("Seed reset successfully")
                self.view.show("SUCCESS",
                               f"Seed reset successfully",
                               "Ok", on_success if on_success else self.view.show_start_frame,
                               "./pictures_db/success_popup_green.png")
            else:
                logger.warning(f"Failed to reset seed (code {hex(sw1*256+sw2)})")
                self.view.show("ERROR", f"Failed to reset seed (code {hex(sw1*256+sw2)})", "Ok",
                               None, "./pictures_db/error_popup_red.png")

        except Exception as e:
            logger.error(f"Failed to reset seed: {e}")
            self.view.show("ERROR", f"Failed to reset seed: {e}", "Ok", None,
                           "./pictures_db/error_popup_red.png")

    def verify_card_authenticity(self):
        """Check the card certificate chain; any unexpected error is reported as not authentic.

        Returns (is_authentic, txt_ca, txt_subca, txt_device, txt_error), as card_verify_authenticity().
        """
        try:
            return self.cc.card_verify_authenticity()
        except Exception as ex:
            logger.error(f"Error while checking card authenticity: {ex}", exc_info=True)
            return False, "(empty)", "(empty)", "(empty)", f"Error while checking card authenticity: {ex}"

    def get_card_label_infos(self):
        """Get label info"""
        if self.cc.card_present:
            response, sw1, sw2, label = self.cc.card_get_label()
            if label is None:
                logger.debug("Label is None")
                return None
            if label == "":
                logger.debug("Label is Blank")
                return ""
            else:
                logger.debug(f"Label found: {label}")
                return label
        else:
            logger.debug("In get_card_label_infos: No card present")
            return None

    # for PIN
    def PIN_dialog(self, msg):
        logger.debug("Entering PIN_dialog method")

        def back_to_start_frame():
            self.view.show_start_frame()
            self.view.update_status()

        while True:
            try:
                logger.debug("Requesting PIN")
                pin = self.view.get_pin(msg)
                logger.debug(f"PIN received: pin={'***' if pin else None}")

                # check pin
                if not pin:
                    logger.info("PIN request cancelled or window closed")
                    #raise ValueError("Device cannot be unlocked without PIN code!")
                    self.view.show(
                        'ERROR', "Device cannot be unlocked without PIN code!", 'Ok',
                        lambda: None,
                        "./pictures_db/error_popup_red.png"
                    )
                    return
                elif len(pin) < 4:
                    logger.warning("PIN length is less than 4 characters")
                    raise ValueError("PIN must have at least 4 characters.")
                elif len(pin) > 16:
                    logger.warning("PIN length is more than 16 characters")
                    raise ValueError("PIN must have maximum 16 characters.")

                # verify pin (can throw PinBlockedError or WrongPinError)
                pin = pin.encode('utf8')
                self.cc.card_verify_PIN_simple(pin)
                return

            except PinBlockedError as e:
                logger.error(f"Critical error: Pin blocked: {e}")
                self.view.show(
                    'ERROR',
                    "Too many wrong PIN! \nYour card has been blocked.",
                    'Ok', lambda: back_to_start_frame(),
                    "./pictures_db/error_popup_red.png"
                )
                return

            except Exception as e:
                logger.error(f"Exception from PIN dialog: {e}")
                self.view.show(
                    'ERROR', str(e), 'Ok',
                    lambda: None,
                    "./pictures_db/error_popup_red.png"
                )

    # only for satochip and seedkeeper
    def card_setup_native_pin(self, pin):
        try:
            logger.debug("In card_setup_native_pin")
            logger.info("Setting up card pin and applet references")

            pin_0 = list(pin.encode('utf8'))
            pin_tries_0 = 0x05
            ublk_tries_0 = 0x01
            ublk_0 = list(urandom(16))  # PUK code
            pin_tries_1 = 0x01
            ublk_tries_1 = 0x01
            pin_1 = list(urandom(16))  # Second pin
            ublk_1 = list(urandom(16))
            secmemsize = 32  # Number of slots reserved in memory cache
            memsize = 0x0000  # RFU
            create_object_ACL = 0x01  # RFU
            create_key_ACL = 0x01  # RFU
            create_pin_ACL = 0x01  # RFU

            logger.info("Sending setup native pin command to card")
            (response, sw1, sw2) = self.cc.card_setup(pin_tries_0, ublk_tries_0, pin_0, ublk_0,
                                                      pin_tries_1, ublk_tries_1, pin_1, ublk_1,
                                                      secmemsize, memsize,
                                                      create_object_ACL, create_key_ACL, create_pin_ACL)

            if sw1 != 0x90 or sw2 != 0x00:
                logger.warning(f"Unable to set up applet! sw12={hex(sw1)} {hex(sw2)}")
                self.view.show('ERROR', f"Unable to set up applet! sw12={hex(sw1)} {hex(sw2)}")
                return False
            else:
                logger.info("Applet setup successfully")
                self.view.update_status()
                self.view.show_start_frame()
                self.view.show_menu_frame()
                self.view.show(
                    'SUCCESS', 'Your card is now setup!', 'Ok',
                    lambda: None,
                    "./pictures_db/success_popup_green.png"
                )
        except Exception as e:
            logger.error(f"An error occurred in card_setup_native_pin: {e}", exc_info=True)

    # only for satochip
    def card_setup_native_seed(self, seed):
        # verify pin
        self.view.update_verify_pin()
        # get authentikey
        try:
            authentikey = self.cc.card_bip32_get_authentikey()
        except UninitializedSeedError:
            # seed dialog...
            authentikey = self.cc.card_bip32_import_seed(seed)
            logger.info(f"authentikey: {authentikey}")
            if authentikey:
                self.view.show('SUCCESS',
                               'Your card is now seeded!',
                               'Ok',
                               lambda: None,
                               "./pictures_db/success_popup_green.png")
                self.view.update_status()
                self.view.show_start_frame()
                self.view.show_menu_frame()

                hex_authentikey = authentikey.get_public_key_hex()
                logger.info(f"Authentikey={hex_authentikey}")
            else:
                self.view.show('ERROR', 'Error when importing seed to Satochip!', 'Ok', None,
                               "./pictures_db/error_popup_red.png")

    ###########################
    """MY SECRETS MANAGEMENT"""
    ###########################

    def get_card_logs(self):
        logger.debug('In get_card_logs start')

        # get raw logs from card
        logs, nbtotal_logs, nbavail_logs = self.cc.seedkeeper_print_logs()

        nblogs = nbtotal_logs if nbtotal_logs < nbavail_logs else nbavail_logs
        logs = logs[0:nblogs]
        json_logs = []
        # convert raw logs to readable data
        for log in logs:
            ins = log[0]
            id1 = log[1]
            id2 = log[2]
            result = log[3]
            if ins == 0xA1:  # encrypted or plain import? depends on value of id2
                ins = 0xA1A if (id2 == 0xFFFF) else 0xA1B
            elif ins == 0xA2:
                ins = 0xA2A if (id2 == 0xFFFF) else 0xA2B
            ins = INS_DIC.get(ins, hex(log[0]))

            id1 = '' if id1 == 0xFFFF else str(id1)
            id2 = '' if id2 == 0xFFFF else str(id2)

            if (result & 0x63C0) == 0x63C0:  # last nible contains number of pin remaining
                remaining_tries = (result & 0x000F)
                result = f'PIN failed - {remaining_tries} tries remaining'
            else:
                result = RES_DIC.get(log[3], hex(log[3]))

            json_logs.append({
                "Operation": ins,
                "ID1": id1,
                "ID2": id2,
                "Result": result
            })

        # Convert to JSON string
        json_string = json.dumps(json_logs)
        logger.debug(f"JSON formatted logs: {json_string}")

        logger.debug(json_logs)
        logger.debug(nbtotal_logs)
        logger.debug(nbavail_logs)

        return nbtotal_logs, nbavail_logs, json_logs

    def seedkeeper_reset_secret(self, sid):
        logger.debug(f"delete secret with id: {sid}")
        try:

            # for v1, secret deletion is not supported
            if self.card_status.get('protocol_version') < 2:
                raise ValueError("Secret deletion is not supported on Seedkeeper v0.1!")

            # no need to verify PIN, it has already been done previously
            response, sw1, sw2, dic = self.cc.seedkeeper_reset_secret(sid)
            if sw1 == 0x90 and sw2 == 0x00:
                # remove secret from secret_headers
                if self.view.secret_headers is not None:
                    self.view.secret_headers = [d for d in self.view.secret_headers if d.get('id') != sid]
                    self.view.seedkeeper_secret_headers_need_update = True

                self.view.show(
                    "SUCCESS",
                    f"Secret deleted successfully\nID: {sid}",
                    "Ok",
                    self.view.show_seedkeeper_list_secrets(),
                    "./pictures_db/success_popup_green.png"
                )
            elif sw1 == 0x9C and sw2 == 0x08:
                self.view.show(
                    "ERROR",
                    f"Secret not found (code 0x9C08)",
                    "Ok",
                    self.view.show_seedkeeper_list_secrets(),
                    "./pictures_db/error_popup_red.png"
                )
            else:
                raise UnexpectedSW12Error(
                    f"Unexpected error during object deletion (error code {hex(256 * sw1 + sw2)})")
        except Exception as ex:
            logger.error(f"failed to delete secret with sid {sid}: {str(ex)}")
            self.view.show(
                "ERROR",
                f"Failed to delete secret with sid {sid}.\n{str(ex)}",
                "Ok",
                self.view.show_seedkeeper_list_secrets(),
                "./pictures_db/error_popup_red.png"
            )

    def seedkeeper_derive_password(self, sid: int, domain: str, login: str, counter: int,
                                   ptype: int, length: int) -> str:
        """Derive a password from the master password secret 'sid' (type 0x91).

        The card computes HMAC-SHA512(key=salt, message=master_password), with
        salt = "pwgen-v1" | SHA256(domain) | SHA256(login) | counter (8 bytes, big endian),
        then the 64 bytes are rendered as a password string (ptype 1-15, character set mask)
        or a BIP39 mnemonic (ptype 0). See passwordDerivation.py.
        Raises ValueError (invalid parameters) or another Exception (card error).
        Nothing is stored: neither the parameters nor the derived password.
        """
        logger.debug(f"seedkeeper_derive_password for secret id: {sid}")  # do not log domain/login
        passwordDerivation.validate_params(domain, login, counter, ptype, length)
        salt = passwordDerivation.build_salt(domain, login, counter)

        # no need to verify PIN, it has already been done previously
        # pysatochip verifies the card signature on the derived bytes, and raises if it does not match
        response, sw1, sw2, dic = self.cc.seedkeeper_derive_master_password(salt, sid)
        sw = 256 * sw1 + sw2
        if sw == 0x9000:
            derived = bytes(dic['derived_data_list'])
            return passwordDerivation.render(derived, ptype, length)
        elif sw == 0x9C31:
            raise UnexpectedSW12Error(
                "Derivation not allowed by the export policy of this master password (code 0x9C31).\n"
                "Only master passwords with plaintext export allowed can be derived.")
        elif sw == 0x9C08:
            raise UnexpectedSW12Error("Secret not found (code 0x9C08)")
        elif sw == 0x6D00:
            raise UnsupportedFeatureError(
                "Password derivation is not supported by this card (code 0x6D00)")
        elif sw == 0x9C06:
            raise UnexpectedSW12Error("PIN required: please reinsert the card and unlock it (code 0x9C06)")
        else:
            raise UnexpectedSW12Error(f"Unexpected error during password derivation (code {hex(sw)})")

    ########################
    """ DECODING SECRETS """
    ########################

    # generic method
    def decode_secret(self, secret: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug(f"Secret type: {TYPE_DIC.get(secret['type'], 'Unknown type')} and subtype: {secret['subtype']}")
        if secret['type'] == TYPE_PASSWORD:
            return self.decode_password(secret)
        elif secret['type'] == TYPE_MASTERSEED:
            if secret['subtype'] == 0x00:
                return self.decode_masterseed(secret)
            else:
                return self.decode_masterseed_mnemonic(secret)
        elif secret['type'] == TYPE_BIP39_MNEMONIC:
            return self.decode_mnemonic(secret)
        elif secret['type'] == TYPE_ELECTRUM_MNEMONIC:
            return self.decode_mnemonic(secret)
        elif secret['type'] == TYPE_DESCRIPTOR:
            return self.decode_descriptor(secret)
        elif secret['type'] == TYPE_DATA:
            return self.decode_data(secret)
        elif secret['type'] == TYPE_2FA_SECRET:
            return self.decode_2fa(secret)
        elif secret['type'] == TYPE_PUBKEY:
            return self.decode_pubkey(secret)
        elif secret['type'] == TYPE_MASTER_PASSWORD:
            return self.decode_master_password(secret)
        elif secret['type'] == TYPE_CREDIT_CARD:
            return self.decode_credit_card(secret)
        elif secret['type'] == TYPE_IDENTITY:
            return self.decode_identity(secret)
        else:
            return self.decode_default(secret)

    def decode_password(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("Decoding password secret")
        result = secret_dict
        try:
            # Initialiser les champs
            result['password'] = ''
            result['login'] = ''
            result['url'] = ''

            # raw secret field
            # subtype 0x00: [password_size(1b) | password_bytes | login_size(1b) | login_bytes | url_size(1b) | url_bytes ]
            # subtype 0x01: [password_size(1b) | password_bytes ], login & url are in the label (see below)
            secret_bytes = binascii.unhexlify(secret_dict['secret'])
            offset = 0
            password_size = secret_bytes[offset]
            offset += 1
            password_bytes = secret_bytes[offset:offset + password_size]
            result['password_bytes'] = password_bytes
            try:
                result['password'] = result['secret_decoded'] = password_bytes.decode('utf-8')
            except Exception as e:
                logger.error(f"Error during password decoding: {str(e)}")
                result['password'] = result['secret_decoded'] = f"error during utf8 decoding: {password_bytes.hex()}"
            offset += password_size

            # login
            if offset < len(secret_bytes):
                login_size = secret_bytes[offset]
                offset += 1
                if login_size > 0 and (offset + login_size) <= len(secret_bytes):
                    login_bytes = secret_bytes[offset:offset + login_size]
                    result['login'] = login_bytes.decode('utf-8')
                    offset += login_size

            # url
            if offset < len(secret_bytes):
                url_size = secret_bytes[offset]
                offset += 1
                if url_size > 0 and (offset + url_size) <= len(secret_bytes):
                    url_bytes = secret_bytes[offset:offset + url_size]
                    result['url'] = url_bytes.decode('utf-8')
                else:
                    result['url'] = ""
                offset += url_size
            else:
                result['url'] = ""

            # subtype SEEDKEEPER_PASSWORD_SUBTYPE_LABEL_WITH_META: login & url are stored in the label
            # (parsed by pysatochip into 'label_dict')
            label_dict = secret_dict.get('label_dict')
            if label_dict is not None:
                result['login'] = label_dict['login']
                result['url'] = label_dict['url']

            return result

        except Exception as e:
            error_msg = f"Error decoding password secret: {str(e)}"
            logger.error(error_msg)
            return result

    def decode_mnemonic(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("Decoding mnemonic secret")
        result = secret_dict
        try:
            # Initialiser les champs
            secret_bytes = binascii.unhexlify(secret_dict['secret'])
            offset = 0
            mnemonic_size = secret_bytes[offset]
            offset += 1
            mnemonic_bytes = secret_bytes[offset:offset + mnemonic_size]
            result['mnemonic'] = result['secret_decoded'] = mnemonic_bytes.decode('utf-8')
            offset += mnemonic_size
            passphrase_size = secret_bytes[offset] if offset < len(secret_bytes) else 0
            offset += 1
            if passphrase_size > 0 and (offset + passphrase_size) <= len(secret_bytes):
                passphrase_bytes = secret_bytes[offset:offset + passphrase_size]
                result['passphrase'] = passphrase_bytes.decode('utf-8')
            else:
                result['passphrase'] = ""

            # master fingerprint
            if secret_dict.get('type') == TYPE_ELECTRUM_MNEMONIC:
                seed = electrum_mnemonic_to_seed(result['mnemonic'], result['passphrase'])
            else:
                seed = bip39_mnemonic_to_seed(result['mnemonic'], result['passphrase'])
            result['master_fingerprint'] = get_master_fingerprint(seed)

            return result
        except Exception as e:
            error_msg = f"Error decoding password secret: {str(e)}"
            logger.error(error_msg)
            return result

    def decode_masterseed_mnemonic(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("Decoding masterseed mnemonic secret")
        result = secret_dict
        try:
            # Initialiser les champs
            secret_bytes = binascii.unhexlify(secret_dict['secret'])
            offset = 0
            masterseed_size = secret_bytes[offset]
            offset += 1
            masterseed_bytes = secret_bytes[offset:offset + masterseed_size]
            result['masterseed_bytes'] = masterseed_bytes
            result['masterseed'] = result['secret_decoded'] = masterseed_bytes.hex()
            result['master_fingerprint'] = get_master_fingerprint(masterseed_bytes)
            offset += masterseed_size

            # wordlist selector
            result['wordlist_selector'] = secret_bytes[offset]
            offset += 1

            # entropy
            entropy_size = secret_bytes[offset]
            offset += 1
            result['entropy'] = secret_bytes[offset:offset + entropy_size]
            offset += entropy_size

            # Mnemonic recovery from entropy
            if result['entropy']:
                mnemonic_instance = Mnemonic("english")  # TODO use according to wordlist_selector!
                result['mnemonic'] = mnemonic_instance.to_mnemonic(result['entropy'])

            # passphrase
            if offset < len(secret_bytes):
                passphrase_size = secret_bytes[offset]
                offset += 1
                if passphrase_size > 0 and (offset + passphrase_size) <= len(secret_bytes):
                    passphrase_bytes = secret_bytes[offset:offset + passphrase_size]
                    result['passphrase'] = passphrase_bytes.decode('utf-8')
                else:
                    result['passphrase'] = ""
                offset += passphrase_size
            else:
                result['passphrase'] = ""

            # descriptor
            # Extract the descriptor size (first 2 bytes)
            if (offset + 2) <= len(secret_bytes):
                descriptor_size = int.from_bytes(secret_bytes[offset:offset+2], byteorder='big')
                logger.debug(f"Decoded descriptor size: {descriptor_size}")
                offset += 2

                # Extract and decode the raw descriptor bytes
                if (offset + descriptor_size) <= len(secret_bytes):
                    descriptor_bytes = secret_bytes[offset:offset+descriptor_size]
                    try:
                        result['descriptor'] = descriptor_bytes.decode('utf-8')
                    except UnicodeDecodeError:
                        result['descriptor'] = descriptor_bytes.hex()
            else:
                logger.debug(f"No descriptor field")
                result['descriptor'] = ""

            return result
        except Exception as e:
            error_msg = f"Error decoding password secret: {str(e)}"
            logger.error(error_msg)
            return result

    def decode_masterseed(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        result = self.decode_1byte_secret(secret_dict)
        result["masterseed"] = result["secret_decoded"]
        return result

    def decode_2fa(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        result = self.decode_1byte_secret(secret_dict)
        result["secret2fa"] = result["secret_decoded"]
        return result

    def decode_pubkey(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        result = self.decode_1byte_secret(secret_dict)
        result["pubkey"] = result["secret_decoded"]
        return result

    def decode_master_password(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        # secret data is [size(1) | master_password]
        result = self.decode_1byte_secret(secret_dict)
        result["master_password"] = result["secret_decoded"]
        return result

    def decode_credit_card(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        """Decode a credit card secret (type 0xC2, see creditCard.py).

        Adds 'cc_label' (descriptor, name, first_digits & last_digits from the header label,
        None if malformed) and 'cc_data' (number, exp, csc, given_name, additional_name &
        family_name from the secret). If the secret cannot be decoded (e.g. export not allowed
        or failed), 'cc_data' is None and 'cc_error' holds the reason.
        """
        logger.debug("Decoding credit card secret")  # do not log card data
        result = secret_dict
        result['cc_label'] = creditCard.get_label_dict(secret_dict)
        result['cc_data'] = None
        result['cc_error'] = ""
        raw = secret_dict.get('secret', "")
        try:
            raw_bytes = binascii.unhexlify(raw)
        except (binascii.Error, TypeError, ValueError):
            # not hex: error message set when export is not allowed or failed
            result['cc_error'] = str(raw)
            return result
        try:
            result['cc_data'] = creditCard.decode_secret(raw_bytes)
        except creditCard.CreditCardFormatError as e:
            logger.error(f"Error decoding credit card secret: {e}")
            result['cc_error'] = f"Failed to decode credit card: {e}"
        return result

    def decode_identity(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        """Decode an identity secret (type 0xC3, see seedkeeperIdentity.py).

        Adds 'identity': a seedkeeperIdentity.Identity with the header fields (label, email,
        names, sex, title, name order) and, if the secret could be decoded, the secret fields;
        None if the header label is malformed. 'identity_secret_ok' tells whether the secret
        fields were decoded; if not, 'identity_error' holds the reason (e.g. export not allowed).
        """
        logger.debug("Decoding identity secret")  # do not log personal data
        result = secret_dict
        result['identity'] = seedkeeperIdentity.header_from_secret_header(secret_dict)
        result['identity_secret_ok'] = False
        result['identity_error'] = ""
        raw = secret_dict.get('secret', "")
        try:
            raw_bytes = binascii.unhexlify(raw)
        except (binascii.Error, TypeError, ValueError):
            # not hex: error message set when export is not allowed or failed
            result['identity_error'] = str(raw)
            return result
        try:
            identity = result['identity'] if result['identity'] is not None else seedkeeperIdentity.Identity()
            result['identity'] = seedkeeperIdentity.decode_secret(raw_bytes, identity)
            result['identity_secret_ok'] = True
        except (ValueError, IndexError) as e:  # UnicodeDecodeError is a ValueError
            logger.error(f"Error decoding identity secret: {e}")
            result['identity_error'] = f"Failed to decode identity: {e}"
        return result

    def decode_data(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        result = self.decode_2bytes_secret(secret_dict)
        result["data"] = result["secret_decoded"]
        return result

    def decode_descriptor(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        result = self.decode_2bytes_secret(secret_dict)
        result["descriptor"] = result["secret_decoded"]
        return result

    "Decoding simple secrets with 1bytes size, like Pubkey, Masterseed & 2FA"
    def decode_1byte_secret(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("decode_1byte_secret")
        result = secret_dict
        try:
            # Initialiser les champs
            secret_bytes = binascii.unhexlify(secret_dict['secret'])
            offset = 0
            secret_size = secret_bytes[offset]
            offset += 1
            secret1b_bytes = secret_bytes[offset:offset + secret_size]
            result['secret_bytes'] = secret1b_bytes
            result['secret_decoded'] = secret1b_bytes.hex()

            return result
        except Exception as e:
            error_msg = f"Unexpected error during 1byte secret decoding: {str(e)}"
            logger.error(error_msg)
            result['secret_decoded'] = error_msg
            return result

    "Decoding secrets with 2bytes size, like Data & Descriptor"
    def decode_2bytes_secret(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("decode_2bytes_secret start")
        result = secret_dict
        try:
            # Initialiser les champs
            secret_bytes = binascii.unhexlify(secret_dict['secret'])

            # Extract the text size (first 2 bytes)
            if len(secret_bytes) < 2:
                result["secret_decoded"] = "Failed to decode data (not enough bytes)"
                return result

            secret_size = int.from_bytes(secret_bytes[:2], byteorder='big')
            logger.debug(f"Decoded text size: {secret_size}")

            # Extract and decode the raw text bytes
            secret2b_bytes = secret_bytes[2:2 + secret_size]
            try:
                result['secret_decoded'] = secret2b_bytes.decode('utf-8')
            except UnicodeDecodeError:
                result['secret_decoded'] = secret2b_bytes.hex()

            return result

        except Exception as e:
            error_msg = f"Unexpected error during 2bytes secret decoding: {str(e)}"
            logger.error(error_msg)
            result['secret_decoded'] = error_msg
            return result

    "Decoding default for unsupported secret format"
    def decode_default(self, secret_dict: Dict[str, Any]) -> Dict[str, Any]:
        logger.debug("decode_default")
        result = secret_dict
        try:
            # Initialiser les champs
            secret_bytes = binascii.unhexlify(secret_dict['secret'])
            result['secret_bytes'] = secret_bytes
            result['secret_decoded'] = secret_bytes.hex()
            return result
        except Exception as e:
            error_msg = f"Unexpected error during secret default decoding: {str(e)}"
            logger.error(error_msg)
            result['secret_decoded'] = error_msg
            return result

    ##########################
    """ IMPORTING SECRETS """
    ##########################

    def generate_random_seed(self, mnemonic_length):
        logger.debug(f"generate_random_seed length {mnemonic_length}")
        strength = 128 if mnemonic_length == 12 else 256
        mnemonic = Mnemonic("english").generate(strength=strength)
        return mnemonic

    def import_password(self, label: str, password: str, login: str = "", url: str = ""):
        """Import a password with subtype SEEDKEEPER_PASSWORD_SUBTYPE_LABEL_WITH_META:
        label (descriptor), login and url are stored in the secret header label, so they
        can be listed without exporting the secret, which only holds the password."""
        logger.debug("import_password start")
        label = label or ""
        login = login or ""
        url = url or ""

        # perform some checks
        # exceptions should be managed in the calling method
        if not (label or login or url):
            raise ValueError("At least one of the label, login or url fields is required.")
        if not password:
            raise ValueError("No password provided!")

        if len(password.encode('utf-8')) > 255:
            raise ValueError("Password is too long (max 255 bytes)!")

        # encode label: [label_size(1b) | label | login_size(1b) | login | url_size(1b) | url]
        try:
            label_list = encode_password_label(label, login, url)
        except ValueError:
            raise ValueError("Label, login and url are too long (max 124 bytes in total)!")

        # encode secret
        secret_encoded = bytes([len(password.encode('utf-8'))]) + password.encode('utf-8')

        # for v1, secret size is limited to 255 bytes
        if self.card_status.get('protocol_version') < 2:
            if len(secret_encoded) > 255:
                raise ValueError("Payload is too long for Seedkeeper v1 (max 255 bytes)!")

        # create dict object for import
        secret_type = TYPE_PASSWORD  # password
        secret_subtype = SEEDKEEPER_PASSWORD_SUBTYPE_LABEL_WITH_META
        export_rights = 0x01  # export in plaintext allowed by default
        secret_dic = {
            'header': self.cc.make_header(secret_type, export_rights, label_list, subtype=secret_subtype),
            'secret_list': list(secret_encoded)
        }

        # verify PIN
        self.view.update_verify_pin()

        # import encoded secret into card
        try:
            sid, fingerprint = self.cc.seedkeeper_import_secret(secret_dic)
        except UnexpectedSW12Error as ex:
            if "0x9c01" in str(ex):  # no memory left
                raise ValueError("Not enough memory available!")
            else:
                raise

        # update secret_headers if it is already populated and set flag
        # if secret_headers is None, we will have to regenerate it completely
        if self.view.secret_headers is not None:
            # same 'label' & 'label_dict' as pysatochip's parse_seedkeeper_header()
            label_dict = {'descriptor': label, 'login': login, 'url': url}
            secret_header = {
                'label': '|'.join(v for v in label_dict.values() if v),
                'label_dict': label_dict,
                'type': secret_type,
                'subtype': secret_subtype,
                'export_rights': export_rights,
                'id': sid,
                'fingerprint': fingerprint
            }
            self.view.secret_headers = [secret_header] + self.view.secret_headers  # prepend
            self.view.seedkeeper_secret_headers_need_update = True

        logger.info(f"Password imported successfully with id: {sid} and fingerprint: {fingerprint}")

        return sid, fingerprint

    def import_masterseed_mnemonic(self, label: str, mnemonic: str, passphrase: Optional[str] = None, descriptor: Optional[str] = None):
        logger.debug("Starting masterseed import process")

        # perform some checks
        # exceptions should be managed in the calling method
        if not label:
            raise ValueError("The label field is mandatory.")
        if not mnemonic:
            raise ValueError("No mnemonic provided!")

        if len(label.encode('utf-8')) > 127:
            raise ValueError("Label is too long (max 127 bytes)!")

        if passphrase:
            if len(passphrase.encode('utf-8')) > 255:
                raise ValueError("Passphrase is too long (max 255 bytes)!")

        if descriptor:
            if len(descriptor.encode('utf-8')) > 65535:
                raise ValueError("descriptor is too long (max 65535 bytes)!")

        # Validate the mnemonic
        # mnemonic = mnemonic.strip()
        # word_count = len(mnemonic.split())
        # if word_count not in [12, 24]:
        #     raise ValueError(f"002 Invalid mnemonic word count: {word_count}. Must be 12 or 24.")

        # Verify mnemonic validity
        MNEMONIC = Mnemonic("english")
        if not MNEMONIC.check(mnemonic):
            raise ValueError("Invalid mnemonic")

        # Generate entropy from mnemonic
        entropy = MNEMONIC.to_entropy(mnemonic)

        # Generate seed
        salt = "mnemonic" + (passphrase or "")
        seed = hashlib.pbkdf2_hmac("sha512", mnemonic.encode("utf-8"), salt.encode("utf-8"), 2048)

        # Prepare the secret data
        wordlist_selector = 0x00  # english
        entropy_list = list(entropy)
        seed_list = list(seed)
        passphrase_list = list(passphrase.encode('utf-8')) if passphrase else []
        descriptor_list = list(descriptor.encode('utf-8')) if descriptor else []

        secret_list = (
                [len(seed_list)] +
                seed_list +
                [wordlist_selector] +
                [len(entropy_list)] +
                entropy_list +
                [len(passphrase_list)] +
                passphrase_list +
                list(len(descriptor_list).to_bytes(2, byteorder='big')) +
                descriptor_list
        )

        # for v1, secret size is limited to 255 bytes
        if self.card_status.get('protocol_version') < 2:
            if len(secret_list) > 255:
                raise ValueError("Payload is too long for Seedkeeper v1 (max 255 bytes)!")

        # Prepare the header
        secret_type = TYPE_MASTERSEED
        export_rights = 0x01  # SECRET_EXPORT_ALLOWED
        subtype = 0x01  # SECRET_SUBTYPE_BIP39

        secret_dic = {
            'header': self.cc.make_header(secret_type, export_rights, label, subtype=subtype),
            'secret_list': secret_list
        }

        # verify PIN
        self.view.update_verify_pin()

        # Import the secret
        try:
            sid, fingerprint = self.cc.seedkeeper_import_secret(secret_dic)
        except UnexpectedSW12Error as ex:
            if "0x9c01" in str(ex):  # no memory left
                raise ValueError("Not enough memory available!")
            else:
                raise

        # update secret_headers if it is already populated and set flag
        # if secret_headers is None, we will have to regenerate it completely
        if self.view.secret_headers is not None:
            secret_header = {
                'label': label,
                'type': secret_type,
                'subtype': 0x01,
                'export_rights': export_rights,
                'id': sid,
                'fingerprint': fingerprint
            }
            self.view.secret_headers = [secret_header] + self.view.secret_headers  # prepend
            self.view.seedkeeper_secret_headers_need_update = True

        logger.debug(f"Masterseed imported successfully with id: {sid} and fingerprint: {fingerprint}")
        return sid, fingerprint

    def import_data(self, label: str, data: str):
        logger.debug("import_data start")

        # Validate input
        if not label:
            raise ValueError("Label is required")
        if not data:
            raise ValueError("Data is required")

        # Prepare the secret data
        secret_type = TYPE_DATA
        secret_subtype = 0x00  # SECRET_SUBTYPE_DEFAULT
        export_rights = 0x01  # SECRET_EXPORT_ALLOWED

        # Encode the data
        data_bytes = data.encode('utf-8')
        data_size = len(data_bytes)
        secret_list = list(data_size.to_bytes(2, byteorder='big')) + list(data_bytes)

        # for v1, secret size is limited to 255 bytes
        if self.card_status.get('protocol_version') < 2:
            if len(secret_list) > 255:
                raise ValueError("Payload is too long for Seedkeeper v1 (max 255 bytes)!")

        # Prepare the secret dictionary
        secret_dic = {
            'header': self.cc.make_header(secret_type, export_rights, label, subtype=secret_subtype),
            'secret_list': secret_list
        }

        # Import the secret
        try:
            sid, fingerprint = self.cc.seedkeeper_import_secret(secret_dic)
        except UnexpectedSW12Error as ex:
            if "0x9c01" in str(ex):  # no memory left
                raise ValueError("Not enough memory available!")
            else:
                raise

        # update secret_headers if it is already populated and set flag
        # if secret_headers is None, we will have to regenerate it completely
        if self.view.secret_headers is not None:
            secret_header = {
                'label': label,
                'type': secret_type,
                'subtype': secret_subtype,
                'export_rights': export_rights,
                'id': sid,
                'fingerprint': fingerprint
            }
            self.view.secret_headers = [secret_header] + self.view.secret_headers  # prepend
            self.view.seedkeeper_secret_headers_need_update = True

        logger.debug(f"Data imported successfully with id: {sid} and fingerprint: {fingerprint}")
        return sid, fingerprint

    def import_credit_card(self, descriptor: str, name: str, number: str, exp_month: str, exp_year: str,
                           csc: str):
        """Import a credit card (type 0xC2, subtype 0x00, see creditCard.py).

        The descriptor, cardholder name and first & last 4 digits of the number are stored in the
        header label, the full number, expiry date (MMYY) and security code in the secret.
        Raises ValueError if a field is invalid.
        """
        logger.debug("import_credit_card start")  # do not log card data

        # validate & encode (raises ValueError with a user message)
        label_bytes, secret_bytes = creditCard.build_credit_card(descriptor, name, number, exp_month, exp_year, csc)

        # for v1, secret size is limited to 255 bytes (a credit card secret is much smaller)
        if self.card_status.get('protocol_version') < 2:
            if len(secret_bytes) > 255:
                raise ValueError("Payload is too long for Seedkeeper v1 (max 255 bytes)!")

        secret_type = TYPE_CREDIT_CARD
        secret_subtype = creditCard.CREDIT_CARD_SUBTYPE
        export_rights = 0x01  # export in plaintext allowed by default
        secret_dic = {
            'header': self.cc.make_header(secret_type, export_rights, label_bytes, subtype=secret_subtype),
            'secret_list': list(secret_bytes)
        }

        # verify PIN
        self.view.update_verify_pin()

        # import encoded secret into card
        try:
            sid, fingerprint = self.cc.seedkeeper_import_secret(secret_dic)
        except UnexpectedSW12Error as ex:
            if "0x9c01" in str(ex):  # no memory left
                raise ValueError("Not enough memory available!")
            else:
                raise

        # update secret_headers if it is already populated and set flag
        # if secret_headers is None, we will have to regenerate it completely
        if self.view.secret_headers is not None:
            label_list = list(label_bytes)
            secret_header = {
                'label': creditCard.label_title(creditCard.decode_label(label_bytes)),
                'label_list': label_list,
                'label_size': len(label_list),
                'type': secret_type,
                'subtype': secret_subtype,
                'export_rights': export_rights,
                'id': sid,
                'fingerprint': fingerprint
            }
            self.view.secret_headers = [secret_header] + self.view.secret_headers  # prepend
            self.view.seedkeeper_secret_headers_need_update = True

        logger.info(f"Credit card imported successfully with id: {sid} and fingerprint: {fingerprint}")
        return sid, fingerprint

    def import_identity(self, values: Dict[str, str]):
        """Import an identity (type 0xC3, subtype 0x00, see seedkeeperIdentity.py).

        values: text of the import form fields (see seedkeeperIdentity.build_identity()).
        The label, email, given & family names and flags (sex, title, name order) are stored
        in the header label, the other fields in the secret.
        Raises ValueError if a field is invalid.
        """
        logger.debug("import_identity start")  # do not log personal data

        # validate & encode (raises ValueError with a user message)
        identity = seedkeeperIdentity.build_identity(values)
        label_bytes = seedkeeperIdentity.encode_header(identity)
        secret_bytes = seedkeeperIdentity.encode_secret(identity)

        # for v1, secret size is limited to 255 bytes
        if self.card_status.get('protocol_version') < 2:
            if len(secret_bytes) > 255:
                raise ValueError("Payload is too long for Seedkeeper v1 (max 255 bytes)!")

        secret_type = TYPE_IDENTITY
        secret_subtype = seedkeeperIdentity.SUBTYPE_DEFAULT
        export_rights = 0x01  # export in plaintext allowed by default
        secret_dic = {
            'header': self.cc.make_header(secret_type, export_rights, label_bytes, subtype=secret_subtype),
            'secret_list': list(secret_bytes)
        }

        # verify PIN
        self.view.update_verify_pin()

        # import encoded secret into card
        try:
            sid, fingerprint = self.cc.seedkeeper_import_secret(secret_dic)
        except UnexpectedSW12Error as ex:
            if "0x9c01" in str(ex):  # no memory left
                raise ValueError("Not enough memory available!")
            else:
                raise

        # update secret_headers if it is already populated and set flag
        # if secret_headers is None, we will have to regenerate it completely
        if self.view.secret_headers is not None:
            label_list = list(label_bytes)
            secret_header = {
                'label': seedkeeperIdentity.list_title(identity),
                'label_list': label_list,
                'label_size': len(label_list),
                'type': secret_type,
                'subtype': secret_subtype,
                'export_rights': export_rights,
                'id': sid,
                'fingerprint': fingerprint
            }
            self.view.secret_headers = [secret_header] + self.view.secret_headers  # prepend
            self.view.seedkeeper_secret_headers_need_update = True

        logger.info(f"Identity imported successfully with id: {sid} and fingerprint: {fingerprint}")
        return sid, fingerprint

    def import_wallet_descriptor(self, label: str, wallet_descriptor: str):
        logger.debug("Starting import of wallet descriptor")

        # Validate input
        if not label:
            raise ValueError("Label is required")
        if not wallet_descriptor:
            raise ValueError("Wallet descriptor is required")

        # Prepare the secret data
        secret_type = TYPE_DESCRIPTOR
        secret_subtype = 0x00  # SECRET_SUBTYPE_DEFAULT
        export_rights = 0x01  # SECRET_EXPORT_ALLOWED

        # Encode the wallet descriptor
        descriptor_bytes = wallet_descriptor.encode('utf-8')
        descriptor_size = len(descriptor_bytes)
        secret_list = list(descriptor_size.to_bytes(2, byteorder='big')) + list(descriptor_bytes)

        if descriptor_size > 65535:  # 2^16 - 1, max value for 2 bytes
            raise ValueError("Wallet descriptor is too long (max 65535 bytes)")

        # for v1, secret size is limited to 255 bytes
        if self.card_status.get('protocol_version') < 2:
            if len(secret_list) > 255:
                raise ValueError("Payload is too long for Seedkeeper v1 (max 255 bytes)!")

        # Prepare the secret dictionary
        secret_dic = {
            'header': self.cc.make_header(secret_type, export_rights, label, subtype=secret_subtype),
            'secret_list': secret_list
        }

        # Import the secret
        try:
            sid, fingerprint = self.cc.seedkeeper_import_secret(secret_dic)
        except UnexpectedSW12Error as ex:
            if "0x9c01" in str(ex):  # no memory left
                raise ValueError("Not enough memory available!")
            else:
                raise

        # update secret_headers if it is already populated and set flag
        if self.view.secret_headers is not None:
            # if secret_headers is None, we will have to regenerate it completely
            secret_header = {
                'label': label,
                'type': secret_type,
                'subtype': secret_subtype,
                'export_rights': export_rights,
                'id': sid,
                'fingerprint': fingerprint
            }
            self.view.secret_headers = [secret_header] + self.view.secret_headers  # prepend
            self.view.seedkeeper_secret_headers_need_update = True

        logger.debug(f"Wallet descriptor imported successfully with id: {sid} and fingerprint: {fingerprint}")
        return id, fingerprint

    def import_pubkey(self, label: str, pubkey_bytes: bytes):
        logger.debug("import_pubkey start")

        # Validate input
        if label:
            if len(label.encode('utf-8')) > 127:
                raise ValueError("Label is too long (max 127 bytes)!")
        else:
            raise ValueError("The label field is mandatory")

        if pubkey_bytes:
            if len(pubkey_bytes) > 255:
                raise ValueError("Pubkey is too long (max 255 bytes)!")
        else:
            raise ValueError("Pubkey is required")

        # Prepare the secret data
        secret_type = TYPE_PUBKEY
        secret_subtype = 0x00  # SECRET_SUBTYPE_DEFAULT
        export_rights = 0x01  # SECRET_EXPORT_ALLOWED

        # Encode the pubkey
        # pubkey_bytes should be in uncompressed format
        secret_encoded = bytes([len(pubkey_bytes)]) + pubkey_bytes

        # Prepare the secret dictionary
        secret_dic = {
            'header': self.cc.make_header(secret_type, export_rights, label, subtype=secret_subtype),
            'secret_list': list(secret_encoded)
        }

        # Import the secret
        try:
            sid, fingerprint = self.cc.seedkeeper_import_secret(secret_dic)
        except UnexpectedSW12Error as ex:
            if "0x9c01" in str(ex):  # no memory left
                raise ValueError("Not enough memory available!")
            else:
                raise

        # update secret_headers if it is already populated and set flag
        # if secret_headers is None, we will have to regenerate it completely
        if self.view.secret_headers is not None:
            secret_header = {
                'label': label,
                'type': secret_type,
                'subtype': secret_subtype,
                'export_rights': export_rights,
                'id': sid,
                'fingerprint': fingerprint
            }
            self.view.secret_headers = [secret_header] + self.view.secret_headers  # prepend
            self.view.seedkeeper_secret_headers_need_update = True

        logger.debug(f"Pubkey imported successfully with id: {sid} and fingerprint: {fingerprint}")
        return sid, fingerprint

    ##########################
    """ SATODIME METHODS """
    ##########################

    def get_coin(self, key_slip44_hex: str, apikeys: dict):

        # if msb is 0, this means we use testnet
        key_slip44_list = list(bytes.fromhex(key_slip44_hex))
        is_testnet = (key_slip44_list[0] & 0x80) == 0x00
        logger.debug("In get_coin(): is_testnet: " + str(is_testnet))
        # now set msb to 1 to normalize
        key_slip44_list[0] = (key_slip44_list[0] | 0x80)
        key_slip44_hex = bytes(key_slip44_list).hex()
        logger.debug("In get_coin(): key_slip44_hex: " + key_slip44_hex)

        if key_slip44_hex == "80000000":
            coin = Bitcoin(is_testnet, apikeys=apikeys)
        elif key_slip44_hex == "80000002":
            coin = Litecoin(is_testnet, apikeys=apikeys)
        # elif key_slip44_hex == "80000003":
        #     coin = Doge(is_testnet, apikeys=apikeys)
        # elif key_slip44_hex == "80000005":
        #     coin = Dash(is_testnet, apikeys=apikeys)
        elif key_slip44_hex == "80000009":
            coin = Counterparty(is_testnet, apikeys=apikeys)
        elif key_slip44_hex == "8000003c":
            coin = Ethereum(is_testnet, apikeys=apikeys)
        elif key_slip44_hex == "8000003d":
            coin = EthereumClassic(is_testnet, apikeys=apikeys)
        # elif key_slip44_hex == "80000089":
        #     coin = RSK(is_testnet, apikeys=apikeys)
        elif key_slip44_hex == "80000091":
            coin = BitcoinCash(is_testnet, apikeys=apikeys)
        # elif key_slip44_hex == "80000207":
        #     coin = BinanceSmartChain(is_testnet, apikeys=apikeys)
        elif key_slip44_hex == "800003c6":
            coin = Polygon(is_testnet, apikeys=apikeys)
        else:
            coin = UnsupportedCoin(is_testnet, key_slip44_hex=key_slip44_hex)
        return coin

    def satodime_on_connect(self):
        logger.debug('In satodime_on_connect()')

        # check setup
        card_info = {}
        card_info['is_owner'] = False
        card_info['is_error'] = False
        card_info['error'] = 'No error'
        card_info['about'] = 'card info are stored in this dict'  # to do!

        if (self.cc.card_present):

            # get satodime status
            try:
                (response, sw1, sw2, self.satodime_status) = self.cc.satodime_get_status()
            except Exception as ex:
                logger.warning(f"Exception during satodime_get_status(): {ex}")
                self.satodime_status = {'unlock_counter': [], 'max_num_keys': 0, 'satodime_keys_status': []}

            self.satodime_nb_vaults = self.satodime_status['max_num_keys']
            self.satodime_vaults_status = self.satodime_status['satodime_keys_status']
            logger.debug(f'In satodime_on_connect() self.satodime_nb_vaults: {self.satodime_nb_vaults}')
            logger.debug(f'In satodime_on_connect() self.satodime_vaults_status: {self.satodime_vaults_status}')

            # reset ownership data cached in cc, as it may come from a previously inserted card (issue #43)
            self.cc.satodime_set_unlock_secret([])
            self.cc.satodime_set_unlock_counter(self.satodime_status['unlock_counter'])

            # get authentikey
            try:
                self.authentikey = self.cc.card_export_authentikey()
                authentikey_comp_hex = self.authentikey.get_public_key_bytes(compressed=True).hex()

                # check for ownership if any and cache ownership data in cc
                config_path = get_config_path()
                if path.isfile(config_path):
                    config = ConfigParser()
                    config.read(config_path)
                    if config.has_option('Satodime', authentikey_comp_hex):
                        unlock_secret_hex = config.get('Satodime', authentikey_comp_hex)
                        unlock_secret = list(bytes.fromhex(unlock_secret_hex))
                        unlock_counter = self.satodime_status['unlock_counter']
                        self.cc.satodime_set_unlock_secret(unlock_secret)
                        self.cc.satodime_set_unlock_counter(unlock_counter)
                        card_info['is_owner'] = True

            except Exception as ex:
                # for satodime v0.1-0.1, authentikey is not available when card has no owner (not setup)
                msg = f"Exception during card_export_authentikey:  {ex}"
                logger.warning(msg)

            # get certificate & validation
            try:
                is_authentic, txt_ca, txt_subca, txt_device, txt_error = self.cc.card_verify_authenticity()
                card_info['is_authentic'] = is_authentic
                card_info['cert_ca'] = txt_ca
                card_info['cert_subca'] = txt_subca
                card_info['cert_device'] = txt_device
                card_info['cert_error'] = txt_error

                # TODO: message if card is not authenticated?
            except Exception as ex:
                logger.warning(f"Error while checking card authenticity: {str(ex)}")
                card_info['is_error'] = True
                card_info['error'] = repr(ex)
                return card_info

            # return true if wizard finishes correctly
            return card_info

        else:
            # no card present
            self.satodime_vaults_info = []
            card_info['is_error'] = True
            card_info['error'] = "No card found. Please insert card"
            return card_info

    def satodime_vaults_get_info(self):
        logger.debug('In satodime_get_vaults_info()')

        # (re)initialize vault data for the current card, as the number of vaults may differ
        # from a previously inserted card
        with self._satodime_fetch_lock:
            self.satodime_fetch_generation += 1
            self.satodime_vaults_info = [{} for _ in range(self.satodime_nb_vaults)]
            self.satodime_vaults_coin_info = [{} for _ in range(self.satodime_nb_vaults)]
            self.satodime_vaults_asset_list = [[] for _ in range(self.satodime_nb_vaults)]
            self.satodime_vaults_fetch_pending = [False] * self.satodime_nb_vaults

        logger.debug(f'In satodime_get_vaults_info() self.satodime_vaults_info: {self.satodime_vaults_info}')
        logger.debug(f'In satodime_get_vaults_info() self.satodime_nb_vaults: {self.satodime_nb_vaults}')

        # get basic info for each vault from smartcard
        for vault_nbr in range(self.satodime_nb_vaults):  # range(self.satodime_nb_vaults):
            self.satodime_vault_get_basic_info(vault_nbr)

        # get balances from blockchain explorers, without waiting for the results
        for vault_nbr in range(self.satodime_nb_vaults):
            self.satodime_fetch_balance_async(vault_nbr)

    def satodime_cancel_balance_fetch(self):
        """Discard the results of pending balance requests, e.g. when the card is removed"""
        with self._satodime_fetch_lock:
            self.satodime_fetch_generation += 1
            self.satodime_vaults_fetch_pending = [False] * len(self.satodime_vaults_fetch_pending)

    def satodime_vault_get_basic_info(self, vault_nbr):
        logger.debug(f'In satodime_vault_get_basic_info vault: {vault_nbr}')

        if (self.cc.card_present):

            # get keyslot status
            try:
                (response, sw1, sw2, vault_info) = self.cc.satodime_get_keyslot_status(vault_nbr)
            except Exception as ex:
                logger.warning(f"Exception during satodime_vault_get_basic_info(): {ex}")
                vault_info = {}

            # get pubkey
            if self.satodime_vaults_status[vault_nbr] in [STATE_SEALED, STATE_UNSEALED]:
                try:
                    (response, sw1, sw2, pubkey_list, pubkey_comp_list) = self.cc.satodime_get_pubkey(
                        vault_nbr)
                    pubkey_hex = bytes(pubkey_list).hex()
                    vault_info['pubkey_hex'] = pubkey_hex
                    logger.debug('PUBKEY:' + pubkey_hex)

                    # recover address from pubkey
                    key_slip44_hex = vault_info['key_slip44_hex']
                    logger.debug('key_slip44_hex:' + key_slip44_hex)
                    try:
                        coin = self.get_coin(key_slip44_hex, self.apikeys)
                        vault_info['coin'] = coin
                        vault_info['name'] = coin.display_name
                        vault_info['symbol'] = coin.coin_symbol

                        if DEBUG_EXPLORER:
                            # use mockup address for testing UI
                            addr = DEBUG_ADDR.get(coin.coin_symbol, coin.pubtoaddr(bytes(pubkey_list)))
                        else:
                            addr = coin.pubtoaddr(bytes(pubkey_list))
                        logger.debug('address: ' + addr)
                        vault_info['address'] = addr

                    except Exception as ex:
                        vault_info['is_error'] = True
                        vault_info['error'] = str(ex)
                        logger.warning(f'Exception with coin: {str(ex)}')

                except Exception as ex:
                    (pubkey_list, pubkey_comp_list) = None, None
                    vault_info['is_error'] = True
                    vault_info['error'] = str(ex)
                    logger.warning(f'Error in satodime_get_pubkey: {str(ex)}')

            else:  # STATE_UNINITIALIZED
                (pubkey_list, pubkey_comp_list) = None, None

            # update state with gathered info
            self.satodime_vaults_info[vault_nbr] = vault_info

        # update layout
        # logger.debug(f'In main_menu satodime_vaults_info: {self.satodime_vaults_info}')
        # logger.debug(f'In main_menu card_event_slots2: {self.card_event_slots}')
        self.card_event = False
        self.satodime_vaults_event = []  # all slots are up-to-date

    def satodime_fetch_balance_async(self, vault_nbr, user_request=False):
        """Fetch the balance and asset list of a vault from blockchain explorers in a background thread.

        Explorer requests may take tens of seconds, so they must not run in the Tk main thread (the UI
        would freeze) nor in the card observer thread (card insertion/removal events would be delayed).
        Until the results arrive, the vault coin info holds a placeholder displayed as "Loading...".
        The view is then notified in its main thread with on_satodime_balance_fetched().
        Returns False if no request was started (vault not sealed/unsealed, or request already pending).
        """
        logger.debug(f'In satodime_fetch_balance_async vault: {vault_nbr}')
        with self._satodime_fetch_lock:
            if self.satodime_vaults_status[vault_nbr] not in [STATE_SEALED, STATE_UNSEALED]:
                return False
            if self.satodime_vaults_fetch_pending[vault_nbr]:
                logger.debug(f'Balance of vault {vault_nbr} is already being fetched')
                return False
            vault_info = self.satodime_vaults_info[vault_nbr]
            coin = vault_info.get('coin')
            addr = vault_info.get('address')
            if coin is None or addr is None:
                return False
            generation = self.satodime_fetch_generation
            previous_coin_info = self.satodime_vaults_coin_info[vault_nbr]
            self.satodime_vaults_coin_info[vault_nbr] = {'is_loading': True}
            self.satodime_vaults_fetch_pending[vault_nbr] = True

        def fetch():
            coin_info = asset_list = None
            try:
                coin_info = coin.get_coin_info(addr)
                logger.debug(f"VAULT #{vault_nbr} coin_info: {coin_info}")
            except Exception as ex:
                logger.warning(f"Exception while fetching coin info of vault {vault_nbr} ({coin} {addr}): {ex}")
            try:
                asset_list = coin.get_asset_list(addr)
                logger.debug(f"VAULT #{vault_nbr} asset_list: {asset_list}")
            except Exception as ex:
                logger.warning(f"Exception while fetching asset list of vault {vault_nbr} ({coin} {addr}): {ex}")

            with self._satodime_fetch_lock:
                if generation != self.satodime_fetch_generation:
                    logger.debug(f"Discarding balance of vault {vault_nbr}: card was removed in the meantime")
                    return
                # on failure, keep previously fetched data (if any)
                self.satodime_vaults_coin_info[vault_nbr] = coin_info if coin_info is not None else previous_coin_info
                if asset_list is not None:
                    self.satodime_vaults_asset_list[vault_nbr] = asset_list
                self.satodime_vaults_fetch_pending[vault_nbr] = False
            is_ok = coin_info is not None and asset_list is not None
            self.view.run_in_main_thread(self.view.on_satodime_balance_fetched, vault_nbr, generation, is_ok, user_request)

        threading.Thread(target=fetch, name=f"satodime-balance-{vault_nbr}", daemon=True).start()
        return True

    def satodime_seal_vault(self, vault_nbr, blockchain, is_testnet, entropy_bytes):
        logger.debug(f'In satodime_seal_vault vault: {vault_nbr} blockchain:{blockchain} is_testnet:{is_testnet}')
        if self.cc.card_present:
            if self.satodime_vaults_status[vault_nbr] == STATE_UNINITIALIZED:
                try:
                    logger.debug(f'In satodime_seal_vault vault: seal vault!')
                    if len(entropy_bytes) > 32:
                        entropy_bytes = hashlib.sha256(entropy_bytes).digest()
                    else:
                        entropy_bytes = entropy_bytes + (32 - len(entropy_bytes)) * bytes([0])
                    (response, sw1, sw2, pubkey_list, pubkey_comp_list) = self.cc.satodime_seal_key(vault_nbr, entropy_bytes)
                    # update vault state & frame
                    if sw1 == 0x90 and sw2 == 0x00:
                        logger.debug(f'In satodime_seal_vault vault sealed successfully!')
                        # import blockchain meta data
                        # metadata part0
                        RFU1 = 0x00
                        RFU2 = 0x00
                        key_asset = 0x01  # 'Coin'  # use default
                        key_slip44 = COIN_DICT.get(blockchain, 0x80000000)
                        if is_testnet:
                            key_slip44 = (key_slip44 & 0x7FFFFFFF)  # set  msb to 0
                        key_slip44 = list(key_slip44.to_bytes(4, 'big'))
                        # key_contract_bytes = b''
                        key_contract = SIZE_CONTRACT * [0x00]  # use default
                        # key_tokenid = ''
                        key_tokenid = SIZE_TOKENID * [0x00]  # use default
                        try:
                            (response, sw1, sw2) = self.cc.satodime_set_keyslot_status_part0(
                                vault_nbr, RFU1, RFU2,
                                key_asset, key_slip44,
                                key_contract, key_tokenid
                            )
                        except Exception as ex:
                            logger.warning(f"Exception during satodime_set_keyslot_status_part0: {ex}")

                        # metadata part1
                        #key_data == '':
                        key_data = SIZE_DATA * [0x00]  # use default
                        try:
                            (response, sw1, sw2) = self.cc.satodime_set_keyslot_status_part1(vault_nbr, key_data)
                        except Exception as ex:
                            logger.warning(f"Exception during satodime_set_keyslot_status_part1: {ex}")

                        # update state
                        self.satodime_vaults_status[vault_nbr] = STATE_SEALED
                        self.satodime_vault_get_basic_info(vault_nbr)
                        self.satodime_vaults_coin_info[vault_nbr] = {}
                        self.satodime_vaults_asset_list[vault_nbr] = []
                        self.satodime_fetch_balance_async(vault_nbr)

                        # reset vault frame to force refresh on next view
                        self.view.satodime_vault_frames[vault_nbr] = None

                        # update overview frame
                        overview_frame = self.view.satodime_overview_frame
                        if overview_frame is not None:
                            overview_frame.update_frame_vault(vault_nbr)

                        # show popup then display vault
                        self.view.show(
                            "SUCCESS",
                            f"Vault #{vault_nbr + 1} sealed successfully!",
                            "Ok",
                            self.view.show_satodime_vault(vault_nbr),
                            "./pictures_db/success_popup_green.png"
                        )
                    else:
                        raise ValueError(f"error code {hex(sw1*256 + sw2)}")

                except Exception as ex:
                    logger.warning(f"Exception in satodime_unseal_vault: {str(ex)}")
                    self.view.show(
                        "ERROR",
                        f"Failed to seal vault #{vault_nbr + 1} ({str(ex)})! \nYou may need to be the card owner to perform this operation.",
                        "Ok",
                        None,
                        "./pictures_db/error_popup_red.png"
                    )

    def satodime_unseal_vault(self, vault_nbr):
        logger.debug(f'In satodime_unseal_vault vault: {vault_nbr}')

        if self.cc.card_present:
            if self.satodime_vaults_status[vault_nbr] == STATE_SEALED:
                try:
                    logger.debug(f'In satodime_unseal_vault vault: unseal vault!')
                    (response, sw1, sw2, entropy_list, privkey_list) = self.cc.satodime_unseal_key(vault_nbr)
                    # update vault state & frame
                    if sw1 == 0x90 and sw2 == 0x00:
                        # update state
                        self.satodime_vaults_status[vault_nbr] = STATE_UNSEALED
                        self.satodime_vaults_info[vault_nbr]['privkey_bytes'] = bytes(privkey_list)
                        self.satodime_vaults_info[vault_nbr]['entropy_bytes'] = bytes(entropy_list)
                        coin = self.satodime_vaults_info[vault_nbr]['coin']
                        self.satodime_vaults_info[vault_nbr]['wif'] = coin.encode_privkey(privkey_list)

                        # update frame
                        vault_frame = self.view.satodime_vault_frames[vault_nbr]
                        vault_frame.update_frame_by_status(vault_nbr, STATE_UNSEALED)

                        # update overview frame
                        overview_frame = self.view.satodime_overview_frame
                        if overview_frame is not None:
                            overview_frame.update_frame_vault(vault_nbr)

                        # show popup then display vault
                        self.view.show(
                            "SUCCESS",
                            f"Vault unsealed successfully",
                            "Ok",
                            self.view.show_satodime_vault(vault_nbr),
                            "./pictures_db/success_popup_green.png"
                        )
                    else:
                        raise ValueError(f"error code {hex(sw1*256 + sw2)}")

                except Exception as ex:
                    logger.warning(f"Exception in satodime_unseal_vault: {str(ex)}")
                    self.view.show(
                        "ERROR",
                        f"Failed to unseal vault ({str(ex)})! \nYou may need to be the card owner to perform this operation.",
                        "Ok",
                        None,
                        "./pictures_db/error_popup_red.png"
                    )

    def satodime_reset_vault(self, vault_nbr):
        logger.debug(f'In satodime_reset_vault vault: {vault_nbr}')

        if self.cc.card_present:
            if self.satodime_vaults_status[vault_nbr] == STATE_UNSEALED:
                try:
                    logger.debug(f'In satodime_reset_vault vault: resetting vault!')
                    (response, sw1, sw2) = self.cc.satodime_reset_key(vault_nbr)
                    # update vault state & frame
                    if sw1 == 0x90 and sw2 == 0x00:
                        # update state
                        self.satodime_vaults_status[vault_nbr] = STATE_UNINITIALIZED
                        self.satodime_vaults_coin_info[vault_nbr] = {}
                        self.satodime_vaults_asset_list[vault_nbr] = []

                        # reset frame
                        self.view.satodime_vault_frames[vault_nbr] = None  # force refresh of frame on next view

                        # update overview frame
                        overview_frame = self.view.satodime_overview_frame
                        if overview_frame is not None:
                            overview_frame.update_frame_vault(vault_nbr)

                        # show popup then display vault
                        self.view.show(
                            "SUCCESS",
                            f"Vault reset successfully",
                            "Ok",
                            self.view.show_satodime_vault(vault_nbr),
                            "./pictures_db/success_popup_green.png"
                        )
                    else:
                        raise ValueError(f"error code {hex(sw1 * 256 + sw2)}")

                except Exception as ex:
                    logger.warning(f"Exception in satodime_reset_vault: {str(ex)}")
                    self.view.show(
                        "ERROR",
                        f"Failed to reset vault ({str(ex)})! \nYou may need to be the card owner to perform this operation.",
                        "Ok",
                        None,
                        "./pictures_db/error_popup_red.png"
                    )

    def satodime_export_privkey(self, vault_nbr) -> (bytes, bytes):
        logger.debug(f'In satodime_export_privkey vault: {vault_nbr}')
        if self.cc.card_present:
            if self.satodime_vaults_status[vault_nbr] == STATE_UNSEALED:
                try:
                    (response, sw1, sw2, entropy_list, privkey_list) = self.cc.satodime_get_privkey(vault_nbr)
                    if sw1 == 0x90 and sw2 == 0x00:
                        self.satodime_vaults_info[vault_nbr]['privkey_bytes'] = bytes(privkey_list)
                        self.satodime_vaults_info[vault_nbr]['entropy_bytes'] = bytes(entropy_list)
                        # privkey_bytes is the sha256(entropy_bytes)
                        # entropy_bytes_hash = hashlib.sha256(bytes(entropy_list)).digest()

                        coin = self.satodime_vaults_info[vault_nbr]['coin']
                        wif = coin.encode_privkey(privkey_list)
                        self.satodime_vaults_info[vault_nbr]['wif'] = wif

                        # show popup
                        self.view.show(
                            "SUCCESS",
                            f"Private key exported successfully from card!",
                            "Ok",
                            None,
                            "./pictures_db/success_popup_green.png"
                        )
                        return bytes(privkey_list), bytes(entropy_list), wif
                    else:
                        raise ValueError(f"error code {hex(sw1*256 + sw2)}")

                except Exception as ex:
                    logger.warning(f"Exception in satodime_export_privkey: {str(ex)}")
                    self.satodime_vaults_info[vault_nbr]['privkey_bytes'] = None
                    self.satodime_vaults_info[vault_nbr]['entropy_bytes'] = None
                    self.satodime_vaults_info[vault_nbr]['wif'] = None
                    self.view.show(
                        "ERROR",
                        f"Failed to export private key from card ({str(ex)})! \nYou may need to be the card owner to perform this operation.",
                        "Ok",
                        None,
                        "./pictures_db/error_popup_red.png"
                    )
                    return None, None, None

    def satodime_transfer_card(self):
        logger.debug(f'In satodime_transfer_card')
        try:
            (response, sw1, sw2) = self.cc.satodime_initiate_ownership_transfer()
            if (sw1 == 0x90) and (sw2 == 0x00):
                # remove old unlock_secret from config file
                try:
                    authentikey_comp_hex = self.authentikey.get_public_key_bytes(compressed=True).hex()
                    config_path = get_config_path()
                    config = ConfigParser()
                    config.read(config_path)
                    config.remove_option('Satodime', authentikey_comp_hex)
                    with open(config_path, 'w') as f:
                        config.write(f)
                except Exception as ex:
                    logger.warning(f"Exception while removing ownership data from config file:  {str(ex)}")
                # show popup
                self.view.show(
                    'SUCCESS',
                    "Transfer of card initiated successfully!",
                    'Ok',
                    None,
                    "./pictures_db/success_popup_green.png"
                )
                return True

            else:
                raise ValueError(f"error code {hex(sw1*256 + sw2)}")

        except Exception as ex:
            logger.warning(f"Exception during satodime_transfer_card: {ex}")
            self.view.show(
                "ERROR",
                f"Failed to transfer card ownership ({str(ex)})",
                'Ok',
                None,
                "./pictures_db/error_popup_red.png"
            )
            return False

    def satodime_take_card_ownership(self):
        logger.debug(f'In satodime_take_card_ownership')
        # these values are not used, just provided for compatibility with Satochip & SeedKeeper
        pin_0 = list(urandom(4))  # RFU #list(values['pin'].encode('utf8'))
        pin_tries_0 = 0x05
        ublk_tries_0 = 0x01
        ublk_0 = list(urandom(16))  # RFU
        pin_tries_1 = 0x01
        ublk_tries_1 = 0x01
        pin_1 = list(urandom(16))  # RFU
        ublk_1 = list(urandom(16))  # RFU
        secmemsize = 32  # 0x0000 # => for satochip
        memsize = 0x0000  # RFU
        create_object_ACL = 0x01  # RFU
        create_key_ACL = 0x01  # RFU
        create_pin_ACL = 0x01  # RFU

        # setup
        try:
            (response, sw1, sw2) = self.cc.card_setup(
                pin_tries_0, ublk_tries_0, pin_0, ublk_0,
                pin_tries_1, ublk_tries_1, pin_1, ublk_1,
                secmemsize, memsize,
                create_object_ACL, create_key_ACL, create_pin_ACL
            )
            if sw1 == 0x90 and sw2 == 0x00:
                logger.info(f"Setup successful!")
                unlock_counter = response[0:SIZE_UNLOCK_COUNTER]
                unlock_secret = response[SIZE_UNLOCK_COUNTER:(SIZE_UNLOCK_COUNTER + SIZE_UNLOCK_SECRET)]
                # cache values in cc
                self.cc.satodime_set_unlock_counter(unlock_counter)
                self.cc.satodime_set_unlock_secret(unlock_secret)

                # save ownership data in config file
                # ownership data is saved as (card_authentikey, unlock_secret) pair
                self.authentikey = self.cc.card_export_authentikey()
                authentikey_comp_hex = self.authentikey.get_public_key_bytes(compressed=True).hex()
                config_path = get_config_path()
                config = ConfigParser()
                if path.isfile(config_path):
                    config.read(config_path)
                if config.has_section("Satodime") is False:
                    config.add_section("Satodime")
                config.set("Satodime", authentikey_comp_hex, bytes(unlock_secret).hex())
                with open(config_path, 'w') as f:
                    config.write(f)

                # show popup to user
                self.view.show(
                    'SUCCESS',
                    "Card ownership taken successfully!",
                    'Ok',
                    None,
                    "./pictures_db/success_popup_green.png"
                )
                return True
            else:
                raise ValueError(f"error code {hex(sw1*256 + sw2)}")

        except Exception as ex:
            logger.warning(f"Exception in satodime_take_card_ownership: {str(ex)}")
            self.view.show(
                "Error",
                f"Failed to take card ownership ({str(ex)})",
                'Ok',
                None,
                "./pictures_db/error_popup_red.png"
            )
            return False



    ##########################
    """ SATOCASH METHODS """
    ##########################

    def satocash_get_balances(self, unit: str):
        """Get balances for tokens stored in the card for a given currency unit, sorted by mints
            based on pysatochip CLI
        """
        logger.debug(f'In satocash_get_balances')
        try:
            dic_info = {"STATE": 0, "KEYSET_INDEX": 1, "AMOUNT": 2, "MINT_INDEX": 3, "UNIT": 4}
            dic_unit = {"sat": 1, "msat": 2, "USD": 3, "EUR": 4}
            unit = dic_unit[unit]

            # get status
            response, sw1, sw2, status_dic = self.cc.satocash_get_status()
            max_nb_mints = status_dic.get('max_nb_mints', 0)
            nb_mints = status_dic.get('nb_mints', 0)
            max_nb_proofs = status_dic.get('max_nb_proofs', 0)
            nb_proofs = status_dic.get('nb_proofs', 0)
            nb_unspent_proofs = status_dic.get('nb_unspent_proofs', 0)
            logger.debug(f"status_dic: {status_dic}")

            # get proof info in raw format
            index_size=128
            info_type_amount_exponent = dic_info['AMOUNT']
            info_type_mint = dic_info['MINT_INDEX']
            amount_exponents = []
            mint_indexes = []
            for index_start in range(0, max_nb_proofs, index_size):
                response, sw1, sw2 = self.cc.satocash_get_proof_info(unit, info_type_amount_exponent, index_start, index_size)
                amount_exponents += response
                response, sw1, sw2 = self.cc.satocash_get_proof_info(unit, info_type_mint, index_start, index_size)
                mint_indexes += response
            logger.debug(f"amount_exponents: {amount_exponents}")
            logger.debug(f"mint_indexes: {mint_indexes}")

            # compute balance for each mint
            amount_unspent_by_mints = max_nb_mints * [0]
            amount_spent_by_mints = max_nb_mints * [0]
            mint_urls = max_nb_mints * ['']
            for index in range(max_nb_proofs):
                mint_index = mint_indexes[index]
                amount_exponent = amount_exponents[index]
                if amount_exponent == 0xFF:
                    amount = 0
                else:
                    if amount_exponent & 0x80 == 0x80:
                        # spent amount
                        amount = 2**(amount_exponent & 0x7f)
                        amount_spent_by_mints[mint_index] += amount
                    else:
                        # unspent amount
                        amount = 2 ** amount_exponent
                        amount_unspent_by_mints[mint_index] += amount

            logger.debug(f"UNSPENT AMOUNTS:")
            for index in range(max_nb_mints):
                if amount_unspent_by_mints[index]!=0:
                    # get mint info
                    response, sw1, sw2, url = self.cc.satocash_export_mint(index)
                    mint_urls[index] = url
                    logger.debug(f"balance: {amount_unspent_by_mints[index]} - mint: {url} - index: {index}")

            logger.debug(f"SPENT AMOUNTS:")
            for index in range(max_nb_mints):
                if amount_spent_by_mints[index] != 0:
                    # get mint info
                    response, sw1, sw2, url = self.cc.satocash_export_mint(index)
                    mint_urls[index] = url
                    logger.debug(f"balance: {amount_spent_by_mints[index]} - mint: {url} - index: {index}")

            return status_dic, mint_urls, amount_unspent_by_mints, amount_spent_by_mints

        except Exception as ex:
            logger.error(f"Error while fetching balances: {ex}")

    def satocash_import_tokenv4(self, tokenv4: str):
        """
        Import a base64 serialized token into satocash.
        Based on pysatochip CLI
        Note: the function may throw if token is ill-formated or if memory is full
        """

        json = self.satocash_deserialize_tokenv4(tokenv4)
        # do not log the token content: proofs are bearer secrets
        logger.debug(f"Importing token: mint: {json.get('m')} unit: {json.get('u')} "
                    f"nb_proofs: {sum(len(token_dic['p']) for token_dic in json['t'])}")
        amount_total = 0

        unit_str = json['u']
        mint_url = json['m']
        mint_index = -1
        # import mint
        response, sw1, sw2, mint_index = self.cc.satocash_import_mint(mint_url)
        logger.info(f"Mint {mint_url} imported into card at index {mint_index}")

        tokens = json['t']
        # for each token
        for token_dic in tokens:
            keyset_id_bytes = token_dic['i']
            keyset_index = 0
            # import keyset_id
            dic_unit = {"sat": 1, "msat": 2, "USD": 3, "EUR": 4}
            unit = dic_unit[unit_str]
            logger.debug(f"unit: {unit}")
            logger.debug(f"keyset_id_bytes: {keyset_id_bytes}")
            logger.debug(f"mint_index: {mint_index}")

            response, sw1, sw2, keyset_index = self.cc.satocash_import_keyset(keyset_id_bytes, mint_index, unit)
            logger.debug(f"Keyset {keyset_id_bytes.hex()} imported into card at index {keyset_index}")


            proofs = token_dic['p']
            # for each proof
            for proof_dic in proofs:
                amount = proof_dic['a']
                amount_total += amount
                secret_hex = proof_dic['s']
                unblinded_key_bytes = proof_dic['c']
                if len(unblinded_key_bytes) != 33:
                    raise ValueError(f"Wrong unblinded_key size: {len(unblinded_key_bytes)} (should be 33)")

                # import proof
                # parse data from string
                amount_exponent = int( math.log(int(amount), 2))  # the amount is actually stored as the power 2 exponent in [0...63]
                logger.debug(f"amount_exponent: {amount_exponent}")
                secret_bytes = bytes.fromhex(secret_hex)
                response, sw1, sw2, proof_index = self.cc.satocash_import_proof(keyset_index, amount_exponent,
                                                                           secret_bytes, unblinded_key_bytes)
                logger.info(f"Token imported into card at index {proof_index}")

        return mint_url, unit_str, amount_total

    def satocash_export_tokenv4(self, unit:str, amount: str):
        """Export a base64 serialized token from satocash for at least a given amount"""
        try:
            amount = int(amount)

            tokenv4_str = ""
            mint_url = ""
            error_msg = ""

            # get status
            response, sw1, sw2, status_dic = self.cc.satocash_get_status()
            max_nb_mints = status_dic.get('max_nb_mints', 0)
            max_nb_keysets = status_dic.get('max_nb_keysets', 0)
            nb_mints = status_dic.get('nb_mints', 0)
            max_nb_proofs = status_dic.get('max_nb_proofs', 0)
            nb_proofs = status_dic.get('nb_proofs', 0)
            nb_unspent_proofs = status_dic.get('nb_unspent_proofs', 0)
            logger.debug(f"max_nb_mints: {max_nb_mints}")
            logger.debug(f"max_nb_keysets: {max_nb_keysets}")
            logger.debug(f"max_nb_proofs: {max_nb_proofs}")
            logger.debug(f"nb_proofs: {nb_proofs}")
            logger.debug(f"nb_unspent_proofs: {nb_unspent_proofs}")

            # get proof info in raw format
            dic_info = {"STATE": 0, "KEYSET_INDEX": 1, "AMOUNT_EXPONENT": 2, "MINT_INDEX": 3, "UNIT": 4}
            dic_unit = {"sat": 1, "msat": 2, "USD": 3, "EUR": 4}
            index_size = 128
            unit_byte = dic_unit[unit]
            info_type_amount_exponent = dic_info['AMOUNT_EXPONENT']
            info_type_mint = dic_info['MINT_INDEX']
            info_type_keyset_index = dic_info['KEYSET_INDEX']
            amount_exponents = []
            mint_indexes = []
            keyset_indexes = []
            for index_start in range(0, max_nb_proofs, 128):
                response, sw1, sw2 = self.cc.satocash_get_proof_info(unit_byte, info_type_amount_exponent, index_start,
                                                                index_size)
                amount_exponents += response
                response, sw1, sw2 = self.cc.satocash_get_proof_info(unit_byte, info_type_mint, index_start, index_size)
                mint_indexes += response
                response, sw1, sw2 = self.cc.satocash_get_proof_info(unit_byte, info_type_keyset_index, index_start,
                                                                index_size)
                keyset_indexes += response
            logger.debug(f"amount_exponents: {amount_exponents}")
            logger.debug(f"mint_indexes: {mint_indexes}")
            logger.debug(f"keyset_indexes: {keyset_indexes}")

            # compute balance for each mint
            # also list keysets by mint and proofs by keyset
            amount_unspent_by_mints = max_nb_mints * [0]
            keyset_indexes_by_mint = max_nb_mints * [set()]
            proof_indexes_by_keyset = max_nb_keysets * [set()]
            amount_available = 0
            mint_index = None
            for proof_index in range(max_nb_proofs):
                mint_index = mint_indexes[proof_index]
                amount_exponent = amount_exponents[proof_index]
                keyset_index = keyset_indexes[proof_index]

                # get proof amount
                if (amount_exponent != 0xFF) and (amount_exponent & 0x80 == 0x00):
                    # unspent amount
                    proof_amount = 2 ** amount_exponent
                    amount_unspent_by_mints[mint_index] += proof_amount
                    keyset_indexes_by_mint[mint_index].add(keyset_index)
                    proof_indexes_by_keyset[keyset_index].add(proof_index)
                    if amount_unspent_by_mints[mint_index] >= amount:
                        # we have reached a sufficient set of proofs
                        amount_available = amount_unspent_by_mints[mint_index]
                        break

            # check that we have sufficient funds
            if amount_available < amount:
                tokenv4_str = ""
                amount_exported = 0
                mint_url = ""
                error_msg = f"Not enough funds available in one mint! \n Amount per mint: {amount_unspent_by_mints}"
                logger.warning(error_msg)
                return tokenv4_str, mint_url, unit, amount_exported, error_msg

            # at this point, we have enough funds in the mint at mint_index
            response, sw1, sw2, mint_url = self.cc.satocash_export_mint(mint_index)
            logger.debug(f"mint_index: {mint_index}")
            logger.debug(f"mint_url: {mint_url}")
            logger.debug(f"amount_available: {amount_available}")

            # select proofs by keysets and get ids from card
            keyset_indexes_subset = keyset_indexes_by_mint[mint_index]
            logger.debug(f"keyset_indexes_subset: {keyset_indexes_subset}")
            response, sw1, sw2, keysets, keysets_dic = self.cc.satocash_export_keysets(list(keyset_indexes_subset))

            # generate tokenv4 dict
            tokenv4_dic = {'m': mint_url, 'u': unit, 'd': 'Satocash token'}
            tokenv4_dic['t'] = []
            for keyset_dic in keysets:
                token_dic = {}

                # get id from card
                keyset_id = keyset_dic['id']
                keyset_index = keyset_dic['index']
                token_dic['i'] = keyset_id

                # get proofs by keyset_index
                token_dic['p'] = []
                proof_indexes_subset = proof_indexes_by_keyset[keyset_index]
                logger.debug(f"proof_indexes_subset: {proof_indexes_subset}")
                # export proofs
                proof_list = self.cc.satocash_export_proofs(list(proof_indexes_subset))
                for proof in proof_list:
                    proof_dic = {
                        'a': proof['amount'],
                        's': proof['secret_hex'],
                        'c': bytes.fromhex(proof['unblinded_key_hex'])
                    }
                    token_dic['p'] += [proof_dic]
                tokenv4_dic['t'] += [token_dic]

            # serialize token dic to string (do not log the token content: proofs are bearer secrets)
            tokenv4_str = self.satocash_serialize_tokenv4(tokenv4_dic)
            logger.info(f"Exported token: mint: {mint_url} unit: {unit} amount: {amount_available} "
                        f"nb_proofs: {sum(len(token_dic['p']) for token_dic in tokenv4_dic['t'])}")

            return tokenv4_str, mint_url, unit, amount_available, error_msg

        except Exception as ex:
            logger.error(f"Error while exporting tokens: {ex}", exc_info=True)
            raise ex

    def satocash_deserialize_tokenv4(self, tokenv4_serialized: str):
        """
        Ingesta a serialized "cashuB<cbor_urlsafe_base64>" token and returns a TokenV4 as json.
        based on Nutshell
        """
        prefix = "cashuB"
        assert tokenv4_serialized.startswith(prefix), Exception(
            f"Token prefix not valid. Expected {prefix}."
        )
        token_base64 = tokenv4_serialized[len(prefix):]
        # if base64 string is not a multiple of 4, pad it with "="
        token_base64 += "=" * (4 - len(token_base64) % 4)

        token = cbor2.loads(base64.urlsafe_b64decode(token_base64))
        return token

    def satocash_serialize_tokenv4(self, tokenv4_dic) -> str:
        """
        Takes a TokenV4 and serializes it as "cashuB<cbor_urlsafe_base64>.
        """
        prefix = "cashuB"
        tokenv4_serialized = prefix
        # encode the token as a base64 string
        tokenv4_serialized += base64.urlsafe_b64encode(
            cbor2.dumps(tokenv4_dic)
        ).decode()
        # remove padding
        tokenv4_serialized = tokenv4_serialized.rstrip("=")
        return tokenv4_serialized
