import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/api_client.dart';
import '../core/auth/auth_repository.dart';
import '../core/auth/sesion.dart';
import '../ui/estado_carga.dart';

/// Pantalla de espera mientras se restaura la sesión y se consulta /me.
/// Si /me falla (sin red, API caída) muestra el error con "Reintentar" (CP-M.5).
class CargandoScreen extends ConsumerWidget {
  const CargandoScreen({super.key});

  /// Invitación pendiente con el email sin verificar (CP-11.3g): manda el correo o comprueba.
  Future<void> _verificar(BuildContext context, WidgetRef ref, {required bool enviar}) async {
    final repo = ref.read(authRepositoryProvider);
    final avisos = ScaffoldMessenger.of(context);
    String texto;
    try {
      if (enviar) {
        await repo.enviarVerificacion();
        texto = 'Te mandamos el enlace a ${repo.actual?.email ?? 'tu correo'}.';
      } else if (await repo.comprobarVerificacion()) {
        ref.invalidate(meProvider);
        return;
      } else {
        texto = 'Tu email todavía no figura verificado.';
      }
    } on AuthException catch (e) {
      texto = e.message;
    }
    avisos.showSnackBar(SnackBar(content: Text(texto)));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final me = ref.watch(meProvider);
    final sinVerificar = me.hasError && comoApiException(me.error!).esEmailSinVerificar;
    return Scaffold(
      body: SafeArea(
        child: me.hasError && !me.isLoading
            ? Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  ErrorConReintento(
                    error: me.error!,
                    onReintentar: () =>
                        sinVerificar ? _verificar(context, ref, enviar: false) : ref.invalidate(meProvider),
                  ),
                  if (sinVerificar)
                    TextButton(
                      onPressed: () => _verificar(context, ref, enviar: true),
                      child: const Text('Enviarme el correo de verificación'),
                    ),
                  TextButton(onPressed: () => ref.read(cerrarSesionProvider)(), child: const Text('Cerrar sesión')),
                ],
              )
            : const Cargando(),
      ),
    );
  }
}
