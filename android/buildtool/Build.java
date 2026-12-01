import com.reandroid.apk.*;
import com.android.apksig.ApkSigner;
import java.io.*;
import java.security.*;
import java.security.cert.X509Certificate;
import java.util.*;

/** Usage: Build <srcDir> <unsigned.apk> <signed.apk> <keystore.p12> <password> */
public class Build {
  public static void main(String[] a) throws Exception {
    ApkModuleXmlEncoder enc = new ApkModuleXmlEncoder();
    enc.scanDirectory(new File(a[0]));
    ApkModule m = enc.getApkModule();
    m.writeApk(new File(a[1]));
    KeyStore ks = KeyStore.getInstance("PKCS12");
    try (InputStream in = new FileInputStream(a[3])) { ks.load(in, a[4].toCharArray()); }
    String alias = ks.aliases().nextElement();
    PrivateKey key = (PrivateKey) ks.getKey(alias, a[4].toCharArray());
    X509Certificate cert = (X509Certificate) ks.getCertificate(alias);
    ApkSigner.SignerConfig sc = new ApkSigner.SignerConfig.Builder("wrenchlight", key, Collections.singletonList(cert)).build();
    new ApkSigner.Builder(Collections.singletonList(sc)).setInputApk(new File(a[1])).setOutputApk(new File(a[2]))
        .setV1SigningEnabled(false).setV2SigningEnabled(true).setMinSdkVersion(24).build().sign();
    System.out.println("signed " + a[2]);
  }
}
