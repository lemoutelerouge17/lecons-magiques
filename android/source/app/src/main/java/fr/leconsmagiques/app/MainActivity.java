package fr.leconsmagiques.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Typeface;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.text.InputType;
import android.util.Size;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;

/** Lecons Magiques : envoie les photos d'une lecon au PC (reseau de la maison). */
public class MainActivity extends Activity {

    private static final int REQ_GALERIE = 1, REQ_PHOTO = 2, REQ_NOTIF = 3, REQ_PDF = 4;
    private static final int MAX_PAGES = 8;
    private static final String CANAL = "lecons_magiques";

    private final ArrayList<Uri> pages = new ArrayList<>();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private Uri photoEnCours;
    private SharedPreferences prefs;
    private LinearLayout vignettes;
    private TextView compteur, statut;
    private EditText champPrenom, champNote;
    private Button boutonEnvoyer;
    private volatile boolean suiviActif = false;

    // ------------------------------------------------------------------ cycle de vie

    @Override
    protected void onCreate(Bundle etat) {
        super.onCreate(etat);
        prefs = getSharedPreferences("lecons", MODE_PRIVATE);
        if (etat != null) {
            ArrayList<Uri> l = etat.getParcelableArrayList("pages");
            if (l != null) pages.addAll(l);
            photoEnCours = etat.getParcelable("photo");
        }
        construireEcran();
        creerCanal();
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_NOTIF);
        }
        recevoirPartage(getIntent());
        if (prefs.getString("code", "").isEmpty()) ouvrirReglages();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        recevoirPartage(intent);
    }

    @Override
    protected void onSaveInstanceState(Bundle etat) {
        super.onSaveInstanceState(etat);
        etat.putParcelableArrayList("pages", pages);
        etat.putParcelable("photo", photoEnCours);
    }

    // ------------------------------------------------------------------ ecran

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v,
                getResources().getDisplayMetrics());
    }

    private Button bouton(String texte, int couleur, View.OnClickListener action) {
        Button b = new Button(this);
        b.setText(texte);
        b.setTextSize(17);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(couleur);
        b.setPadding(dp(12), dp(14), dp(12), dp(14));
        b.setOnClickListener(action);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(10);
        b.setLayoutParams(lp);
        return b;
    }

    private TextView etiquette(String texte) {
        TextView t = new TextView(this);
        t.setText(texte);
        t.setTextSize(15);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(0, dp(16), 0, dp(4));
        return t;
    }

    private void construireEcran() {
        ScrollView defilement = new ScrollView(this);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(18), dp(14), dp(18), dp(24));
        defilement.addView(col);

        TextView titre = new TextView(this);
        titre.setText("Envoie la leçon au PC");
        titre.setTextSize(24);
        titre.setTypeface(Typeface.DEFAULT_BOLD);
        col.addView(titre);
        TextView aide = new TextView(this);
        aide.setText("Prends chaque page en photo (8 maximum) ou choisis le PDF de la leçon. "
                + "Le PC prépare l'explication "
                + "avec sa voix et des dessins, puis l'ouvre sur le PC.");
        aide.setTextSize(14);
        aide.setPadding(0, dp(4), 0, dp(6));
        col.addView(aide);

        col.addView(bouton("📷  Prendre une page en photo", Color.parseColor("#1565C0"),
                v -> prendrePhoto()));
        col.addView(bouton("🖼  Choisir dans la galerie", Color.parseColor("#1976D2"),
                v -> ouvrirGalerie()));
        col.addView(bouton("📄  Choisir un PDF", Color.parseColor("#6A1B9A"),
                v -> ouvrirPdf()));

        compteur = etiquette("");
        col.addView(compteur);
        HorizontalScrollView hs = new HorizontalScrollView(this);
        vignettes = new LinearLayout(this);
        vignettes.setOrientation(LinearLayout.HORIZONTAL);
        hs.addView(vignettes);
        col.addView(hs);
        Button vider = bouton("Retirer toutes les pages", Color.parseColor("#9E9E9E"), v -> {
            pages.clear();
            rafraichir();
        });
        col.addView(vider);

        col.addView(etiquette("Prénom de l'enfant"));
        champPrenom = new EditText(this);
        champPrenom.setSingleLine(true);
        champPrenom.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        champPrenom.setText(prefs.getString("prenom", ""));
        col.addView(champPrenom);

        col.addView(etiquette("Sujet ou consigne (facultatif)"));
        champNote = new EditText(this);
        champNote.setHint("Ex. : les volcans, ou « insiste sur les mots difficiles »");
        champNote.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        champNote.setMinLines(2);
        col.addView(champNote);

        boutonEnvoyer = bouton("Envoyer au PC", Color.parseColor("#2E7D32"), v -> envoyer());
        boutonEnvoyer.setTextSize(20);
        col.addView(boutonEnvoyer);

        statut = new TextView(this);
        statut.setTextSize(16);
        statut.setGravity(Gravity.CENTER_HORIZONTAL);
        statut.setPadding(0, dp(16), 0, dp(8));
        col.addView(statut);

        col.addView(bouton("⚙  Réglages", Color.parseColor("#616161"), v -> ouvrirReglages()));

        setContentView(defilement);
        rafraichir();
    }

    private void rafraichir() {
        int nbPdf = 0;
        for (Uri u : pages) if (estPdf(u)) nbPdf++;
        int nbImg = pages.size() - nbPdf;
        String txt = pages.isEmpty() ? "Aucune page pour l'instant" : "";
        if (nbImg > 0) txt += nbImg + (nbImg > 1 ? " photos" : " photo");
        if (nbPdf > 0) txt += (nbImg > 0 ? " + " : "") + nbPdf + " PDF";
        if (!pages.isEmpty()) txt += " prêt" + (pages.size() > 1 ? "s" : "");
        compteur.setText(txt);
        vignettes.removeAllViews();
        for (Uri u : pages) {
            if (estPdf(u)) {
                TextView tv = new TextView(this);
                LinearLayout.LayoutParams lpp = new LinearLayout.LayoutParams(dp(84), dp(110));
                lpp.rightMargin = dp(8);
                tv.setLayoutParams(lpp);
                tv.setGravity(Gravity.CENTER);
                tv.setBackgroundColor(Color.parseColor("#FFF4D6"));
                tv.setTextColor(Color.parseColor("#7A4B00"));
                tv.setTextSize(12);
                tv.setPadding(dp(4), dp(4), dp(4), dp(4));
                tv.setText("📄\n" + nomDe(u));
                vignettes.addView(tv);
                continue;
            }
            ImageView iv = new ImageView(this);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(84), dp(110));
            lp.rightMargin = dp(8);
            iv.setLayoutParams(lp);
            iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
            try {
                iv.setImageBitmap(getContentResolver().loadThumbnail(u, new Size(240, 320), null));
            } catch (Exception e) {
                iv.setImageResource(android.R.drawable.ic_menu_gallery);
            }
            vignettes.addView(iv);
        }
    }

    private void afficherStatut(String texte) {
        ui.post(() -> statut.setText(texte));
    }

    private void toast(String t) {
        Toast.makeText(this, t, Toast.LENGTH_LONG).show();
    }

    // ------------------------------------------------------------------ photos

    private void ajouter(Uri u) {
        if (u == null) return;
        if (pages.size() >= MAX_PAGES) {
            toast("8 pages maximum.");
            return;
        }
        pages.add(u);
    }

    private void recevoirPartage(Intent i) {
        if (i == null || i.getAction() == null) return;
        String a = i.getAction();
        if (Intent.ACTION_SEND.equals(a)) {
            ajouter(i.getParcelableExtra(Intent.EXTRA_STREAM));
        } else if (Intent.ACTION_SEND_MULTIPLE.equals(a)) {
            ArrayList<Uri> l = i.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (l != null) for (Uri u : l) ajouter(u);
        } else {
            return;
        }
        i.setAction(null);
        rafraichir();
    }

    private void prendrePhoto() {
        if (pages.size() >= MAX_PAGES) {
            toast("8 pages maximum.");
            return;
        }
        try {
            ContentValues v = new ContentValues();
            v.put(MediaStore.Images.Media.DISPLAY_NAME, "lecon_" + System.currentTimeMillis() + ".jpg");
            v.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
            v.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/Lecons Magiques");
            photoEnCours = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, v);
            Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            i.putExtra(MediaStore.EXTRA_OUTPUT, photoEnCours);
            i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            startActivityForResult(i, REQ_PHOTO);
        } catch (ActivityNotFoundException e) {
            toast("Aucune application d'appareil photo trouvée.");
        } catch (Exception e) {
            toast("Impossible d'ouvrir l'appareil photo : " + e.getMessage());
        }
    }

    private boolean estPdf(Uri u) {
        try {
            String type = getContentResolver().getType(u);
            if ("application/pdf".equals(type)) return true;
        } catch (Exception ignore) { }
        String s = u.toString().toLowerCase();
        return s.endsWith(".pdf");
    }

    private String nomDe(Uri u) {
        try (android.database.Cursor c = getContentResolver().query(u,
                new String[]{android.provider.OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                String n = c.getString(0);
                if (n != null && !n.isEmpty()) return n;
            }
        } catch (Exception ignore) { }
        return "lecon.pdf";
    }

    /** Lit le PDF tel quel (40 Mo maximum) : c'est le PC qui le decoupe en pages. */
    private byte[] lireFichier(Uri u) throws Exception {
        try (InputStream s = getContentResolver().openInputStream(u)) {
            if (s == null) throw new Exception("fichier illisible");
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            byte[] tampon = new byte[65536];
            int n;
            while ((n = s.read(tampon)) > 0) {
                b.write(tampon, 0, n);
                if (b.size() > 40 * 1024 * 1024) throw new Exception("PDF trop lourd (40 Mo maximum)");
            }
            return b.toByteArray();
        }
    }

    private void ouvrirPdf() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.setType("application/pdf");
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        try {
            startActivityForResult(i, REQ_PDF);
        } catch (ActivityNotFoundException e) {
            toast("Aucun gestionnaire de fichiers trouvé.");
        }
    }

    private void ouvrirGalerie() {
        Intent i = new Intent(Intent.ACTION_GET_CONTENT);
        i.setType("image/*");
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        try {
            startActivityForResult(Intent.createChooser(i, "Pages de la leçon"), REQ_GALERIE);
        } catch (ActivityNotFoundException e) {
            toast("Aucune galerie trouvée.");
        }
    }

    @Override
    protected void onActivityResult(int code, int resultat, Intent data) {
        super.onActivityResult(code, resultat, data);
        if (code == REQ_PHOTO) {
            if (resultat == RESULT_OK && photoEnCours != null) {
                ajouter(photoEnCours);
            } else if (photoEnCours != null) {
                try { getContentResolver().delete(photoEnCours, null, null); } catch (Exception ignore) { }
            }
            photoEnCours = null;
        } else if ((code == REQ_GALERIE || code == REQ_PDF) && resultat == RESULT_OK && data != null) {
            ClipData clip = data.getClipData();
            if (clip != null) {
                for (int k = 0; k < clip.getItemCount(); k++) ajouter(clip.getItemAt(k).getUri());
            } else {
                ajouter(data.getData());
            }
        }
        rafraichir();
    }

    /** Lit la photo, la remet a l'endroit (EXIF) et la reduit (2000 px, JPEG 85). */
    private byte[] preparerImage(Uri u) throws Exception {
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        try (InputStream s = getContentResolver().openInputStream(u)) {
            BitmapFactory.decodeStream(s, null, o);
        }
        int echelle = 1;
        while (Math.max(o.outWidth, o.outHeight) / (echelle * 2) >= 2000) echelle *= 2;
        BitmapFactory.Options o2 = new BitmapFactory.Options();
        o2.inSampleSize = echelle;
        Bitmap bmp;
        try (InputStream s = getContentResolver().openInputStream(u)) {
            bmp = BitmapFactory.decodeStream(s, null, o2);
        }
        if (bmp == null) throw new Exception("photo illisible");
        int rotation = 0;
        try (InputStream s = getContentResolver().openInputStream(u)) {
            int or = new ExifInterface(s).getAttributeInt(ExifInterface.TAG_ORIENTATION,
                    ExifInterface.ORIENTATION_NORMAL);
            if (or == ExifInterface.ORIENTATION_ROTATE_90) rotation = 90;
            else if (or == ExifInterface.ORIENTATION_ROTATE_180) rotation = 180;
            else if (or == ExifInterface.ORIENTATION_ROTATE_270) rotation = 270;
        } catch (Exception ignore) { }
        float f = Math.min(1f, 2000f / Math.max(bmp.getWidth(), bmp.getHeight()));
        if (rotation != 0 || f < 1f) {
            Matrix m = new Matrix();
            m.postScale(f, f);
            m.postRotate(rotation);
            bmp = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);
        }
        ByteArrayOutputStream sortie = new ByteArrayOutputStream();
        bmp.compress(Bitmap.CompressFormat.JPEG, 85, sortie);
        return sortie.toByteArray();
    }

    // ------------------------------------------------------------------ reseau

    private String adresse() {
        String a = prefs.getString("adresse", "").trim();
        if (!a.startsWith("http")) a = "http://" + a;
        while (a.endsWith("/")) a = a.substring(0, a.length() - 1);
        return a;
    }

    private HttpURLConnection ouvrir(String chemin, String methode) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(adresse() + chemin).openConnection();
        c.setRequestMethod(methode);
        c.setConnectTimeout(8000);
        c.setReadTimeout(60000);
        c.setRequestProperty("X-Jarvis-Code", prefs.getString("code", ""));
        return c;
    }

    private JSONObject lire(HttpURLConnection c) throws Exception {
        int code = c.getResponseCode();
        InputStream s = code >= 400 ? c.getErrorStream() : c.getInputStream();
        String texte = "";
        if (s != null) {
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            byte[] tampon = new byte[8192];
            int n;
            while ((n = s.read(tampon)) > 0) b.write(tampon, 0, n);
            s.close();
            texte = b.toString("UTF-8");
        }
        c.disconnect();
        try {
            return new JSONObject(texte);
        } catch (Exception e) {
            JSONObject j = new JSONObject();
            j.put("ok", false);
            j.put("message", "Réponse inattendue du PC (code " + code + ").");
            return j;
        }
    }

    private static void champ(OutputStream o, String limite, String nom, String valeur) throws Exception {
        o.write(("--" + limite + "\r\nContent-Disposition: form-data; name=\"" + nom
                + "\"\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        o.write(valeur.getBytes(StandardCharsets.UTF_8));
        o.write("\r\n".getBytes(StandardCharsets.UTF_8));
    }

    private static void fichier(OutputStream o, String limite, String nom, String nomFichier,
                                byte[] donnees) throws Exception {
        String type = nomFichier.endsWith(".pdf") ? "application/pdf" : "image/jpeg";
        o.write(("--" + limite + "\r\nContent-Disposition: form-data; name=\"" + nom
                + "\"; filename=\"" + nomFichier + "\"\r\nContent-Type: " + type + "\r\n\r\n")
                .getBytes(StandardCharsets.UTF_8));
        o.write(donnees);
        o.write("\r\n".getBytes(StandardCharsets.UTF_8));
    }

    private void envoyer() {
        final String prenom = champPrenom.getText().toString().trim();
        final String note = champNote.getText().toString().trim();
        if (pages.isEmpty() && note.isEmpty()) {
            toast("Ajoute au moins une photo, un PDF ou écris un sujet.");
            return;
        }
        prefs.edit().putString("prenom", prenom).apply();
        boutonEnvoyer.setEnabled(false);
        afficherStatut("Préparation des pages…");
        final ArrayList<Uri> copie = new ArrayList<>(pages);
        new Thread(() -> {
            try {
                String limite = "----LeconsMagiques" + System.currentTimeMillis();
                ArrayList<byte[]> images = new ArrayList<>();
                ArrayList<String> noms = new ArrayList<>();
                for (Uri u : copie) {
                    if (estPdf(u)) {
                        images.add(lireFichier(u));
                        noms.add("lecon" + (noms.size() + 1) + ".pdf");
                    } else {
                        images.add(preparerImage(u));
                        noms.add("page" + (noms.size() + 1) + ".jpg");
                    }
                }
                afficherStatut("Envoi au PC…");
                HttpURLConnection c = ouvrir("/api/explication", "POST");
                c.setDoOutput(true);
                c.setChunkedStreamingMode(64 * 1024);
                c.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + limite);
                try (OutputStream o = new BufferedOutputStream(c.getOutputStream())) {
                    champ(o, limite, "prenom", prenom);
                    champ(o, limite, "note", note);
                    for (int k = 0; k < images.size(); k++) {
                        fichier(o, limite, "photos", noms.get(k), images.get(k));
                    }
                    o.write(("--" + limite + "--\r\n").getBytes(StandardCharsets.UTF_8));
                }
                JSONObject r = lire(c);
                if (r.optBoolean("ok")) {
                    ui.post(() -> {
                        pages.clear();
                        champNote.setText("");
                        rafraichir();
                    });
                    afficherStatut("✅ Le PC a bien reçu la leçon. Il prépare l'explication…");
                    suivre();
                } else {
                    afficherStatut("❌ " + r.optString("message", "Erreur inconnue."));
                    ui.post(() -> boutonEnvoyer.setEnabled(true));
                }
            } catch (Exception e) {
                afficherStatut("❌ Impossible de joindre le PC.\nVérifie que le téléphone est sur le "
                        + "Wi-Fi de la maison et que Leçons Magiques est lancé sur le PC.\n(" + e.getMessage() + ")");
                ui.post(() -> boutonEnvoyer.setEnabled(true));
            }
        }).start();
    }

    /** Interroge le PC toutes les 5 s jusqu'a la fin de la preparation. */
    private void suivre() {
        suiviActif = true;
        long debut = System.currentTimeMillis();
        while (suiviActif && System.currentTimeMillis() - debut < 20 * 60 * 1000) {
            try {
                Thread.sleep(5000);
                JSONObject e = lire(ouvrir("/api/explication/etat", "GET"));
                if (e.optBoolean("en_cours")) {
                    long s = (System.currentTimeMillis() - debut) / 1000;
                    afficherStatut("⏳ Le PC prépare l'explication… (" + (s / 60) + " min "
                            + (s % 60) + " s)\nTu peux fermer l'appli, tu recevras une notification.");
                    continue;
                }
                JSONObject d = e.optJSONObject("dernier");
                if (d != null) {
                    boolean ok = d.optBoolean("ok");
                    String m = d.optString("message", ok ? "C'est prêt !" : "Échec.");
                    afficherStatut((ok ? "🎉 " : "❌ ") + m);
                    notifier(ok ? "C'est prêt !" : "La préparation a échoué", m);
                    break;
                }
            } catch (Exception ignore) {
                // coupure Wi-Fi passagere : on reessaie
            }
        }
        suiviActif = false;
        ui.post(() -> boutonEnvoyer.setEnabled(true));
    }

    // ------------------------------------------------------------------ notification

    private void creerCanal() {
        NotificationChannel canal = new NotificationChannel(CANAL, "Explications prêtes",
                NotificationManager.IMPORTANCE_DEFAULT);
        getSystemService(NotificationManager.class).createNotificationChannel(canal);
    }

    private void notifier(String titre, String texte) {
        try {
            Notification n = new Notification.Builder(this, CANAL)
                    .setSmallIcon(R.drawable.ic_lecons)
                    .setContentTitle(titre)
                    .setContentText(texte)
                    .setStyle(new Notification.BigTextStyle().bigText(texte))
                    .setAutoCancel(true)
                    .build();
            getSystemService(NotificationManager.class).notify(1, n);
        } catch (Exception ignore) {
            // notifications refusees : le statut reste affiche dans l'appli
        }
    }

    // ------------------------------------------------------------------ reglages

    private void ouvrirReglages() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(20), dp(8), dp(20), 0);
        TextView t1 = new TextView(this);
        t1.setText("Adresse du PC (onglet « Appli mobile » sur le PC)");
        l.addView(t1);
        EditText adr = new EditText(this);
        adr.setSingleLine(true);
        adr.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        adr.setText(prefs.getString("adresse", ""));
        adr.setHint("ex : http://192.168.1.20:8791");
        l.addView(adr);
        TextView t2 = new TextView(this);
        t2.setText("Code d'accès (6 chiffres, onglet « Appli mobile »)");
        t2.setPadding(0, dp(12), 0, 0);
        l.addView(t2);
        EditText code = new EditText(this);
        code.setSingleLine(true);
        code.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        code.setText(prefs.getString("code", ""));
        l.addView(code);

        new AlertDialog.Builder(this)
                .setTitle("Réglages")
                .setView(l)
                .setPositiveButton("Enregistrer et tester", (d, w) -> {
                    prefs.edit().putString("adresse", adr.getText().toString().trim())
                            .putString("code", code.getText().toString().trim()).apply();
                    tester();
                })
                .setNegativeButton("Annuler", null)
                .show();
    }

    private void tester() {
        afficherStatut("Test de la connexion…");
        new Thread(() -> {
            try {
                JSONObject r = lire(ouvrir("/api/explication/ping", "GET"));
                afficherStatut(r.optBoolean("ok") ? "✅ Connecté à Leçons Magiques !"
                        : "❌ " + r.optString("message", "Refusé."));
            } catch (Exception e) {
                afficherStatut("❌ Leçons Magiques ne répond pas à cette adresse.\n(" + e.getMessage() + ")");
            }
        }).start();
    }
}
